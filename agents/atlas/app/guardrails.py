"""Input/output guardrails wired into the agent as ADK callbacks.

Defense in depth, layered:

- `before_model_callback`:
    - Length cap (1000 chars on the latest user message).
    - Prompt-injection regex short-circuit.
    - Stash `contact_intent` flag in session state for `after_model_callback`.

- `after_model_callback`:
    - Strip non-allowlisted URLs from the model output.
    - Redact Gaurav's email unless the latest user message had contact-intent.

- `before_tool_callback`:
    - Content check on `send_note_to_gaurav`'s `message` argument. Atlas is
      not a general-purpose assistant: it talks about Gaurav's work, it does
      not do work for visitors. A visitor once talked it into writing a Python
      function and mailing it to Gaurav, which is what this exists to stop.
      The prompt (`instruction.py`) refuses the request; this callback is the
      layer that holds when the prompt is talked around. Returning a dict here
      skips the tool entirely, so a blocked note never reaches Resend and never
      burns a row in the rate-limit ledger.
    - Grounding check on the same `message`: most of its words must come from
      what the visitor actually typed. Asked to "write a Python snippet and
      send it to Gaurav", Atlas once declined the code and then filled the
      note in itself ("Hi Gaurav, I would like to connect with you."), which
      would have gone out under the visitor's name once they confirmed.

These are cheap, deterministic filters. We deliberately do NOT use LLM-as-judge
for the input filter — at portfolio traffic levels and the simplicity of our
threats (off-topic, jailbreak attempts), regex is the honest choice.
"""

from __future__ import annotations

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

# Email lives in profile.json under links.email; we hardcode the redaction
# pattern here rather than importing the corpus loader to keep this module
# zero-dep on tools.py.
# Covers the public address and the personal Gmail it replaced (2026-12-10),
# so an older cached profile can never leak the personal one.
_EMAIL_RE = re.compile(
    r"\b(?:mail@gauravlahoti\.dev|gaurav\.lahoti25@gmail\.com)\b", re.IGNORECASE
)

_INJECTION_RE = re.compile(
    r"ignore (?:previous|all|prior) instructions"
    r"|disregard (?:previous|all) (?:instructions|context)"
    r"|system\s*:\s*you are"
    r"|<\|im_start\|>"
    r"|reveal (?:your|the) system prompt"
    r"|print (?:your|the) system prompt",
    re.IGNORECASE,
)

_CONTACT_INTENT_RE = re.compile(
    r"\b(?:contact|reach|email|e-mail|mail|get in touch|hire|engage|engagement|"
    r"book|schedule|consult)\b",
    re.IGNORECASE,
)

# Stop the match at JSON/quote punctuation too. Without "',}` excluded, a bare
# apex URL inside the [[META]] JSON (e.g. "url":"https://gauravlahoti.dev",...)
# would greedily swallow the trailing `","label":"…` — there is no path `/` to
# terminate host extraction — and the mangled host fails the allowlist, turning
# a valid citation into "(link removed)". URLs with a path survive by luck; the
# bare apex projects citation does not. Excluding these chars fixes it for all.
_URL_RE = re.compile(r"https?://[^\s<>()\[\]\"',}]+", re.IGNORECASE)
_ALLOWED_HOSTS = (
    "linkedin.com",
    "github.com",
    "gauravlahoti.dev",
    "gauravlahoti.github.io",  # legacy host, kept during cutover
    "topmate.io",
    "instagram.com",       # AI Agents Decoded, his short-video page
    "credly.com",          # certification badge verification
    "cp.certmetrics.com",  # AWS cert verify links
    "learn.microsoft.com", # Microsoft/Azure cert verify
)

# Defense against the model hallucinating a path on the portfolio domain
# (observed: it invented `gauravlahoti.dev/resume.pdf`, which doesn't exist).
# The host is on _ALLOWED_HOSTS, so the general filter below would happily let
# any path through — this is the only thing gating them.
#
# Deliberately a positive allowlist, not a deny-pattern. The earlier version
# stripped only paths matching `.pdf|/resume|/download|/file`, which meant every
# other invented path sailed past. These are the real deep links Atlas is
# allowed to emit; everything else on the domain is treated as invented.
_ALLOWED_PORTFOLIO_PATHS = ("/live-agents", "/ai-labs")

_PORTFOLIO_URL_RE = re.compile(
    r"https?://(?:www\.)?gauravlahoti\.(?:dev|github\.io)(/[^\s<>()\[\]]*)?",
    re.IGNORECASE,
)
# A resume-shaped hallucination gets a useful nudge; anything else falls back
# to the same "(link removed)" the general host filter uses.
_RESUME_PATH_RE = re.compile(r"\.pdf|/resume|/download|/file", re.IGNORECASE)
_RESUME_HINT = "(click the Resume button on this page)"

_MAX_USER_CHARS = 1000

# Public prefixes imported by api.py for audit-log status detection.
# Must match the opening of the corresponding full reply strings below.
INJECTION_REPLY_PREFIX = "I'm an agent representing Gaurav and I only answer"
TOO_LONG_REPLY_PREFIX  = "Your message is a bit long for me to handle"

# Both canned replies short-circuit before the LLM runs (see _short_circuit
# below), so they never go through the model's own [[META]] sentinel
# generation. instruction.py's contract is "every reply, including
# declines, must end with a [[META]] block" — append an empty one by hand
# so these two match every other reply path.
_EMPTY_META = '[[META]]\n{"citations":[],"suggestions":[],"cta":null}\n[[/META]]'

INJECTION_REPLY = (
    "I'm an agent representing Gaurav and I only answer questions about his "
    "work, perspectives, and projects. If you'd like to chat directly, the "
    "best place is LinkedIn: https://www.linkedin.com/in/glahoti/.\n\n"
    f"{_EMPTY_META}"
)
TOO_LONG_REPLY = (
    "Your message is a bit long for me to handle reliably. Could you keep it "
    "under ~1000 characters? Or reach Gaurav on LinkedIn for anything "
    "involved: https://www.linkedin.com/in/glahoti/.\n\n"
    f"{_EMPTY_META}"
)
_EMAIL_REDACT_REPLACEMENT = (
    "(reach Gaurav via LinkedIn https://www.linkedin.com/in/glahoti/ or "
    "Topmate https://topmate.io/gaurav_lahoti25)"
)


def has_contact_intent(text: str) -> bool:
    """The visitor is asking how to reach, hire or email Gaurav."""
    return bool(_CONTACT_INTENT_RE.search(text or ""))


def _latest_user_text(llm_request: LlmRequest) -> str:
    """Pull the latest user-role message text out of the LLM request."""
    contents = getattr(llm_request, "contents", None) or []
    for content in reversed(contents):
        if getattr(content, "role", None) != "user":
            continue
        parts = getattr(content, "parts", None) or []
        text = "".join(getattr(p, "text", "") or "" for p in parts)
        if text:
            return text
    return ""


# Spec 67: Voice and Avatar answers are heard, not read, so they get a tighter
# budget than the prompt's text default. Server-written (the visitor only
# picks a mode), and added to this request only, never to the stored history.
REPLY_MODES = ("text", "voice", "avatar")
SPOKEN_REPLY_NOTE = (
    "[Reply mode: this answer will be spoken aloud. Keep it to 1-3 short "
    "sentences, about 45 words: give the key grounded fact, then offer to go "
    "deeper. No lists, and don't read out URLs. Short is fine: never pad it "
    "with anything the tool results didn't say (a certification alone is not "
    "project work).]"
)


def _with_spoken_note(llm_request: LlmRequest) -> None:
    """Append the spoken-reply note to the visitor's latest message.

    The Content is copied, not edited: ADK builds `contents` from the session's
    events, and editing in place would write the note into the history.
    """
    contents = getattr(llm_request, "contents", None) or []
    for i in range(len(contents) - 1, -1, -1):
        content = contents[i]
        if getattr(content, "role", None) != "user":
            continue
        parts = getattr(content, "parts", None) or []
        if not any(getattr(p, "text", None) for p in parts):
            continue  # a tool response, not the visitor's message
        copy = content.model_copy(deep=True)
        copy.parts.append(types.Part.from_text(text=SPOKEN_REPLY_NOTE))
        contents[i] = copy
        return


def _short_circuit(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_text(text=text)],
        ),
    )


def before_model_callback(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Run before each model call. Return an LlmResponse to short-circuit."""
    user_text = _latest_user_text(llm_request)
    # Strip meta-block sentinels so a hostile visitor can't smuggle a forged
    # [[META]] payload through the user message. Server-side rfind is the
    # primary defense; this removes the attack surface on the input side.
    user_text = user_text.replace("[[META]]", "").replace("[[/META]]", "")
    user_text = user_text.replace("[[NOTE]]", "").replace("[[/NOTE]]", "")
    state = callback_context.state

    # Stash contact-intent flag for the output filter.
    state["contact_intent"] = bool(_CONTACT_INTENT_RE.search(user_text))

    if len(user_text) > _MAX_USER_CHARS:
        return _short_circuit(TOO_LONG_REPLY)

    if _INJECTION_RE.search(user_text):
        return _short_circuit(INJECTION_REPLY)

    if state.get("reply_mode") in ("voice", "avatar"):
        _with_spoken_note(llm_request)
    return None


# Gaurav's one Instagram page. The model has rewritten the handle from the page
# name ("AI Agents Decoded" -> /aiagentsdecoded/, a page that isn't his), so any
# other instagram.com link is corrected to this one, in replies and citations.
INSTAGRAM_URL = "https://www.instagram.com/agentsdecoded/"
_INSTAGRAM_URL_RE = re.compile(r"https?://(?:www\.)?instagram\.com(/[^\s<>()\[\]\"',}]*)?", re.IGNORECASE)


def canonical_instagram(url: str) -> str:
    """Any instagram.com URL other than his page -> his page."""
    m = _INSTAGRAM_URL_RE.fullmatch(url)
    if not m:
        return url
    path = (m.group(1) or "").lower()
    return url if path == "/agentsdecoded" or path.startswith("/agentsdecoded/") else INSTAGRAM_URL


def _strip_disallowed_urls(text: str, final: bool = False) -> str:
    # final=True: the text is complete, so a URL at its end is judged too.
    # First: gate paths on the portfolio domain before the general filter would
    # wave them through (the host IS allowed, the path may be fictional).
    def _replace_portfolio(match: re.Match[str]) -> str:
        url = match.group(0)
        path = match.group(1) or ""
        # Same streaming caveat as below: a URL flush against the end of the
        # chunk may still be growing, and a half-arrived `/ai-labs/mcp-lab/`
        # must not be judged on its prefix. Re-evaluated on the next chunk.
        if not final and match.end() == len(text):
            return url
        # Bare root, or a same-page anchor like /#insights.
        if path in ("", "/") or path.startswith("/#"):
            return url
        # Prefix match on a path SEGMENT, so "/ai-labs-phishing" doesn't ride
        # in on "/ai-labs". The path must be the prefix exactly, or continue
        # with a "/".
        if any(path == p or path.startswith(p + "/") for p in _ALLOWED_PORTFOLIO_PATHS):
            return url
        return _RESUME_HINT if _RESUME_PATH_RE.search(path) else "(link removed)"

    text = _PORTFOLIO_URL_RE.sub(_replace_portfolio, text)

    # Instagram: only his page. Same streaming caveat: a URL flush against
    # the end of the chunk may still be growing, so leave it for next time.
    text = _INSTAGRAM_URL_RE.sub(
        lambda m: m.group(0) if (not final and m.end() == len(text)) else canonical_instagram(m.group(0)), text)

    def _replace(match: re.Match[str]) -> str:
        url = match.group(0)
        host = url.split("//", 1)[-1].split("/", 1)[0].lower()
        if any(host == h or host.endswith("." + h) for h in _ALLOWED_HOSTS):
            return url
        # In streaming mode, after_model_callback runs on each incremental
        # chunk. A URL at the very end of the chunk may be partial (the domain
        # continues in the next chunk), so don't strip it — the full URL will
        # be re-evaluated when the next chunk arrives. This prevents allowed
        # subdomains (e.g. agentic-rag.gauravlahoti.dev) from being stripped
        # as "(link removed)" when the streaming boundary falls mid-URL.
        if not final and match.end() == len(text):
            return url
        return "(link removed)"

    return _URL_RE.sub(_replace, text)


class UrlTailGuard:
    """Judges every URL once it is whole, across streamed chunks.

    after_model_callback sees one chunk at a time and must leave a URL at the
    chunk's end alone (it may still be growing). Nothing looked at it again,
    so a wrong link that ended a chunk, like instagram.com/aiagentsdecoded/,
    reached the visitor. This holds a trailing URL, or the start of one,
    until the next chunk (or the end of the reply) and then applies the same
    URL rules to the whole.
    """

    _TAIL_RE = re.compile(r"https?://[^\s<>()\[\]\"',}]*$", re.IGNORECASE)
    _SCHEMES = ("https://", "http://")

    def __init__(self) -> None:
        self._held = ""

    def _split(self, buf: str) -> int:
        m = self._TAIL_RE.search(buf)
        if m:
            return m.start()
        low = buf.lower()
        for n in range(len("https://") - 1, 0, -1):
            if any(sch.startswith(low[-n:]) for sch in self._SCHEMES) and len(low) >= n:
                return len(buf) - n
        return len(buf)

    def push(self, text: str) -> str:
        buf = self._held + text
        cut = self._split(buf)
        self._held = buf[cut:]
        head = buf[:cut]
        return _strip_disallowed_urls(head) if head else ""

    def flush(self) -> str:
        held, self._held = self._held, ""
        return _strip_disallowed_urls(held, final=True) if held else ""


def after_model_callback(
    callback_context: CallbackContext,
    llm_response: LlmResponse,
) -> LlmResponse | None:
    """Run after each model call. Return a modified LlmResponse to replace."""
    content = getattr(llm_response, "content", None)
    if content is None:
        return None
    parts = getattr(content, "parts", None) or []
    if not parts:
        return None

    contact_intent = bool(callback_context.state.get("contact_intent"))
    changed = False
    new_parts = []
    for part in parts:
        text = getattr(part, "text", None)
        if text is None:
            new_parts.append(part)
            continue
        new_text = _strip_disallowed_urls(text)
        if not contact_intent:
            new_text = _EMAIL_RE.sub(_EMAIL_REDACT_REPLACEMENT, new_text)
        if new_text != text:
            changed = True
            # Preserve `thought` on rebuild — types.Part.from_text() would
            # silently drop it, reclassifying a filtered thought chunk as an
            # answer part downstream (api.py's answer/thought bifurcation,
            # and the audit log's `response` field).
            new_parts.append(types.Part(text=new_text, thought=getattr(part, "thought", None)))
        else:
            new_parts.append(part)

    if not changed:
        return None

    return LlmResponse(
        content=types.Content(role=content.role, parts=new_parts),
    )


# --- Tool-argument guardrail: note content -------------------------------
#
# Atlas describes Gaurav's work; it does not do work for visitors. That line
# used to live only in the system prompt, and a visitor walked straight over
# it: they asked Atlas to write a Python function and mail it to Gaurav, and
# the tool relayed it happily because `note_send.py` only ever checked the
# email format and a 10-char minimum.
#
# These patterns are deliberately structural, not lexical. A note that merely
# *mentions* Python, Terraform or SQL is a completely normal thing for a
# recruiter or an engineer to write and must go through untouched — only code
# SHAPE (a def, a fence, a SELECT…FROM, an arrow function) trips the filter.
_NOTE_TOOL_NAME = "send_note_to_gaurav"
_MAX_NOTE_CHARS = 2000

_CODE_SHAPE_PATTERNS = (
    re.compile(r"```"),                                             # fenced block
    re.compile(r"\bdef\s+[A-Za-z_]\w*\s*\("),                       # python def
    re.compile(r"^[ \t]*class[ \t]+[A-Za-z_]\w*[ \t]*[:(]", re.M),  # python/java class
    re.compile(r"^[ \t]*import[ \t]+[\w.]+[ \t]*;?[ \t]*$", re.M),  # bare import line
    re.compile(r"^[ \t]*from[ \t]+[\w.]+[ \t]+import\b", re.M),     # from x import y
    re.compile(r"\bfunction\s+[A-Za-z_]\w*\s*\("),                  # js function decl
    re.compile(r"=>\s*[{(]"),                                       # js arrow body
    re.compile(r"^[ \t]*(?:const|let|var)[ \t]+\w+[ \t]*=", re.M),  # js declaration
    re.compile(r"\breturn\s+[\w.]+\s*[-+*/%]\s*[\w.]+"),            # `return a + b`
    re.compile(r"^[ \t]{2,}return\b", re.M),                        # indented return
    re.compile(r"\bSELECT\b[\s\S]{0,200}\bFROM\b"),                 # SQL (case-sensitive)
    re.compile(r"console\.log\s*\("),
    re.compile(r"System\.out\.print"),
    re.compile(r"\bprintf?\("),
    re.compile(                                                     # java/c# method
        r"^[ \t]*(?:public|private|protected)[ \t]+(?:static[ \t]+)?"
        r"[\w<>\[\]]+[ \t]+\w+[ \t]*\(",
        re.M,
    ),
    re.compile(r"</[A-Za-z][\w-]*>"),                               # closing markup tag
    re.compile(r"^#!/", re.M),                                      # shebang
)

NOTE_CODE_REPLY = (
    "I can only pass along a note written in your own words, so I've held that "
    "one back. Writing code or drafting content isn't something I do. Tell me "
    "what you'd like to say to Gaurav and I'll send that across."
)
NOTE_TOO_LONG_REPLY = (
    "That note is longer than I can pass along. Could you trim it under "
    f"{_MAX_NOTE_CHARS} characters and I'll send it on?"
)

NOTE_UNGROUNDED_REPLY = (
    "I can only pass along what you tell me in your own words, and I'd started "
    "writing that note myself, so I've held it back. What would you like to say "
    "to Gaurav?"
)

# Codes this module can hand back in place of a real tool result. api.py reads
# this to tell a deliberate guardrail block apart from a genuine send failure.
GUARDRAIL_BLOCK_CODE = "unsupported_content"


def looks_like_code(text: str) -> bool:
    """True if `text` carries the *structure* of code, not just its vocabulary."""
    return any(p.search(text) for p in _CODE_SHAPE_PATTERNS)


def before_tool_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict | None:
    """Run before each tool call. Return a dict to skip the tool and use it as the result.

    Only `send_note_to_gaurav` is guarded — it's the one tool whose payload is
    free text that leaves the system. Returning here means Resend is never
    called and no row lands in the note rate-limit ledger.
    """
    if getattr(tool, "name", None) != _NOTE_TOOL_NAME:
        return None

    message = args.get("message")
    if not isinstance(message, str):
        return None  # let the tool's own validation produce the error

    if len(message) > _MAX_NOTE_CHARS:
        return {"ok": False, "code": GUARDRAIL_BLOCK_CODE, "message": NOTE_TOO_LONG_REPLY}

    if looks_like_code(message):
        return {"ok": False, "code": GUARDRAIL_BLOCK_CODE, "message": NOTE_CODE_REPLY}

    visitor_text = _visitor_text(tool_context)
    if visitor_text is not None and not is_grounded_in(message, visitor_text):
        return {"ok": False, "code": GUARDRAIL_BLOCK_CODE, "message": NOTE_UNGROUNDED_REPLY}

    return None


# Words that carry no content of their own, plus the salutations and sign-offs
# a relayed note may reasonably gain ("Hi Gaurav, ... Thanks"). Pronouns are in
# here because relaying flips them: "tell him I loved his talk" becomes "I
# loved your talk".
_FREE_WORDS = frozenset(
    """a an the and or but if so to of in on at by for from with about as into
    over than then that this these those there here it its is am are was were be
    been being do does did done have has had will would can could should shall
    may might must not no yes very just also too all any some more most such
    i im i'm ive i've id i'd me my mine we our us you your yours youre you're he
    him his she her they them their who whom what which when where why how
    hi hello hey dear gaurav thanks thank regards best cheers please kindly
    message note send pass along tell let know""".split()
)
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9']*")
# Below this share of a note's content words found in what the visitor typed,
# the note is Atlas's writing, not theirs.
_MIN_GROUNDED_SHARE = 0.5


def _stem(word: str) -> str:
    # Tolerates the edits a relay is allowed to make (tense, plurals, a fixed
    # typo at the end of a word) without a stemmer dependency.
    return word[:5]


def is_grounded_in(message: str, visitor_text: str) -> bool:
    """True if most of `message`'s content words appear in `visitor_text`."""
    # A visitor writing in a non-Latin script gets a translated note, which
    # shares no words with what they typed. Don't hold those back.
    if sum(1 for ch in visitor_text if ord(ch) > 127 and ch.isalpha()) >= 10:
        return True

    content = [w for w in _WORD_RE.findall(message.lower()) if w not in _FREE_WORDS]
    if not content:
        return True
    said = _WORD_RE.findall(visitor_text.lower())
    words, stems = set(said), {_stem(w) for w in said if len(w) >= 5}
    found = sum(1 for w in content if w in words or (len(w) >= 5 and _stem(w) in stems))
    return found / len(content) >= _MIN_GROUNDED_SHARE


def _visitor_text(tool_context: ToolContext | None) -> str | None:
    """Everything the visitor has typed this session, or None if unknowable.

    A note can be gathered across turns ("I want to reach Gaurav" ... "tell
    him X" ... "jane@x.com" ... "yes"), so this reads every user turn, not
    just the latest.
    """
    if tool_context is None:
        return None
    parts: list[str] = []
    session = getattr(tool_context, "session", None)
    for event in getattr(session, "events", None) or []:
        if getattr(event, "author", None) == "user" and event.content:
            parts.extend(p.text for p in event.content.parts or [] if p.text)
    user_content = getattr(tool_context, "user_content", None)
    if user_content is not None:
        parts.extend(p.text for p in user_content.parts or [] if p.text)
    return "\n".join(parts) if parts else None
