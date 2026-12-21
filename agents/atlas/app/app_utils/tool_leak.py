"""Catch a tool call written out as the reply (found while testing spec 98).

Now and then the model skips the real tool call and types one into the answer
instead. Visitors saw replies that opened like
`out:default_api:get_ai_labs[{description:..., url:https://.../loops-lab/}]`,
or a "```json" block of lab records, with made-up lab names and dead links.
Same question, other runs: fine. So it is intermittent and not tied to any
one question.

`ToolLeakGuard` sits on the visible stream, in front of the working-note
filter. It holds back only the first few words of the reply, which is enough
to tell. A reply that is not a leak is released untouched. A leak is dropped
and the caller (api.py) runs the turn once more with a short server nudge,
the same way it already does for a reply that came back empty.

Only the opening is checked, on purpose: every leak seen so far starts the
reply, and scanning the whole reply for code-looking text would flag honest
answers that mention a tool name in passing.
"""

from __future__ import annotations

import re

# Held until this many non-space characters have arrived, then decided. Short
# enough that the first word still reaches the visitor (and the voice) at once
# for ordinary replies: five or six words.
_DECIDE_AT = 24
# Whatever happens, never hold more than this.
_HOLD_LIMIT = 120

# A reply never opens with these. Each one is how a model prints a tool call
# or its result: the tool-code wrapper, the ADK function namespace, a call
# line, a code fence, raw JSON, or a bare run of digits trailing an ellipsis
# (the stray id seen in front of a leaked JSON block).
_LEAK_HEAD_RE = re.compile(
    r"""^\s*(?:
        (?:out:|tool_code|tool_outputs?|print\()          # wrapper
      | default_api\b                                      # ADK namespace
      | (?:[a-z_]+\.)?get_[a-z_]+\(                        # get_ai_labs(...), api.get_x(
      | ```                                                # a code fence
      | \[\s*\{ | \{\s*["']                                # raw JSON
      | \.{2,}\s*\d{6,}                                    # "...4000302832599763595"
    )""",
    re.IGNORECASE | re.VERBOSE,
)
# ...or the namespace turning up anywhere in the opening words.
_LEAK_ANYWHERE_RE = re.compile(r"default_api|tool_code|function_call", re.IGNORECASE)


class ToolLeakGuard:
    """push(chunk) -> (text to show, leaked). Once `leaked` is True the caller
    discards the attempt: this guard returns "" for everything after."""

    def __init__(self) -> None:
        self._buf = ""
        self._decided = False
        self.leaked = False

    def _verdict(self) -> bool:
        head = self._buf[:_HOLD_LIMIT]
        return bool(_LEAK_HEAD_RE.match(head) or _LEAK_ANYWHERE_RE.search(head))

    def push(self, chunk: str) -> tuple[str, bool]:
        if self.leaked:
            return "", True
        if self._decided:
            return chunk, False
        self._buf += chunk
        if len(self._buf.strip()) < _DECIDE_AT and len(self._buf) < _HOLD_LIMIT:
            # An unmistakable leak can be called early; otherwise keep holding.
            if self._verdict():
                self.leaked, self._buf = True, ""
                return "", True
            return "", False
        if self._verdict():
            self.leaked, self._buf = True, ""
            return "", True
        self._decided = True
        out, self._buf = self._buf, ""
        return out, False

    def flush(self) -> tuple[str, bool]:
        """End of stream: a short reply still being held is decided now."""
        if self.leaked:
            return "", True
        if self._decided or not self._buf:
            return "", False
        if self._verdict():
            self.leaked, self._buf = True, ""
            return "", True
        self._decided = True
        out, self._buf = self._buf, ""
        return out, False


# --- the spoken side: a tool call said as words (Atlas fix plan, 2026-12-14) ---
# Gemini Live now and then speaks a call instead of making it: the captions of
# a hands-free call read "Goodbye, and have a great day. call end_conversation()",
# no tool call arrived, and the call stayed open. Unlike the text path, the
# words can't be retried (the audio has already played), so this filter only
# keeps the call out of the captions and the logged answer, and reports when
# the call was end_conversation so the caller can end the call anyway.
#
# A call is one unbroken token (snake_case name, ADK namespace, or tool-code
# wrapper, with its argument list), optionally led by "call" or "calling".
_CALL_TOKEN = r"""(?:
    (?:default_api\.)?(?:end_conversation|show_on_site|send_resume|send_note_to_gaurav|get_[a-z_]+)
        (?:\s*\([^)]*\)?)?
  | default_api\S*
  | tool_code\S*
  | [a-z]+(?:_[a-z]+)+\s*\([^)]*\)?
)"""
_SPOKEN_CALL_RE = re.compile(
    r"\s*(?:\b(?:call|calling)\s+)?\b" + _CALL_TOKEN, re.IGNORECASE | re.VERBOSE
)
_END_CALL_RE = re.compile(r"end_conversation", re.IGNORECASE)
# What a call can start with, so a fragment ending in one is held a moment.
_CALL_STARTS = ("call", "calling", "default_api", "tool_code", "end_conversation",
                "show_on_site", "send_resume", "send_note_to_gaurav", "get_")
_SPOKEN_HOLD_LIMIT = 120


def _hold_from(text: str) -> int:
    """Index where the part that might still turn into a call begins: the
    last word if it could start one ("call", "end_", "get_pro"), the "call"
    before it, or a name whose argument list is still open."""
    tail = text.rstrip()
    hold = len(tail)  # trailing space waits for the next word
    words = list(re.finditer(r"\S+", tail))
    if words:
        last = words[-1]
        w = last.group(0).lower()
        if "_" in w or "(" in w or any(k.startswith(w) for k in _CALL_STARTS):
            hold = last.start()
            if len(words) > 1 and words[-2].group(0).lower() in ("call", "calling"):
                hold = words[-2].start()
    open_at = tail.rfind("(")
    if open_at != -1 and ")" not in tail[open_at:]:
        name = re.search(r"(\S+)\s*$", tail[:open_at])
        if name and "_" in name.group(1):
            hold = min(hold, name.start(1))
    while hold > 0 and text[hold - 1].isspace():
        hold -= 1
    return hold


class SpokenCallFilter:
    """push(chunk) -> caption text to release. A call said as words never
    reaches the captions; `ended` turns True once one was end_conversation.

    Fragments that could be the start of a call ("call", "end_", "get_pro")
    are held until the next fragment or `flush()`, so the visible delay is at
    most one word. Released text is never taken back.
    """

    def __init__(self) -> None:
        self._raw = ""
        self._sent = 0
        self.ended = False
        self.leaked = False

    def _clean(self, text: str) -> str:
        def drop(m: re.Match) -> str:
            self.leaked = True
            if _END_CALL_RE.search(m.group(0)):
                self.ended = True
            return ""
        return _SPOKEN_CALL_RE.sub(drop, text)

    def push(self, chunk: str) -> str:
        self._raw += chunk
        clean = self._clean(self._raw)
        hold = _hold_from(clean)
        if len(clean) - hold > _SPOKEN_HOLD_LIMIT:
            hold = len(clean)
        return self._release(clean, hold)

    def flush(self) -> str:
        """End of a generation: release what was held, and start afresh."""
        clean = self._clean(self._raw)
        out = self._release(clean, len(clean.rstrip()))
        self._raw, self._sent = "", 0
        return out

    def _release(self, clean: str, upto: int) -> str:
        if upto <= self._sent:
            return ""
        out = clean[self._sent:upto]
        self._sent = upto
        return out
