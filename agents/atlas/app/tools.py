"""Portfolio retrieval + action tools.

Each function here is registered as an ADK tool. Functions are plain Python —
ADK derives the JSON schema from the type hints + docstring. Retrieval tools
read live data via `app.corpus_live`, which fetches the canonical JSON from
gauravlahoti.dev with a short TTL and falls back to the bundled snapshot in
`app/corpus/` if the network is unavailable. This means edits to the site's
`content/*.json` are reflected by the agent without a redeploy.

The retrieval tools make no outbound HTTP themselves beyond that data fetch.
The action tool (`send_resume`) talks to Resend's REST API and the
resume-gate Worker for rate-limit bookkeeping.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx
from google.adk.tools.tool_context import ToolContext

from app import corpus_live
from app.app_utils.conversation import turns_from_events
from app.app_utils.note_send import send_note_email
from app.app_utils.resume_send import send_resume_email

log = logging.getLogger(__name__)

_CORPUS_DIR = Path(__file__).parent / "corpus"
_RESUME_MD: str = (_CORPUS_DIR / "resume.md").read_text(encoding="utf-8")

# Public site origin, used to resolve the site-relative `href` values in
# ai-concepts.json into absolute URLs before they reach the model. Deliberately
# not CORPUS_LIVE_BASE: that may point at localhost during development, and a
# localhost link in a visible reply would be wrong (and stripped anyway).
_SITE_BASE = "https://gauravlahoti.dev"

# Live site-stats endpoint (resume-gate Worker). Public, 1h CDN-cached. Returns
# {"ok": true, "total_conversations": N}. Mirrors profile.json links.agentStatsApi.
_STATS_URL = os.getenv(
    "AGENT_STATS_URL",
    "https://gaurav-portfolio-resume-gate.gaurav-lahoti25.workers.dev/api/agent-stats",
)
_STATS_TTL = 60  # seconds — short in-process cache on top of the Worker's CDN cache
_stats_cache: dict[str, Any] = {"value": None, "ts": 0.0}
_stats_lock = asyncio.Lock()

_stats_client: httpx.AsyncClient | None = None


def _get_stats_client() -> httpx.AsyncClient:
    global _stats_client
    if _stats_client is None:
        _stats_client = httpx.AsyncClient(timeout=3.0)
    return _stats_client


# Gaurav's Instagram page (spec 113 follow-up, 2026-12-08). profile.json holds
# only the URL, so the model needs one line on what it is to route to it.
INSTAGRAM_ABOUT = ("AI Agents Decoded: Gaurav's Instagram page of short videos that explain AI "
                   "agents through his own labs and agents. The handle is @agentsdecoded (no 'ai' "
                   "prefix); link it only as links.instagram, exactly as given.")


async def get_profile() -> dict:
    """Return Gaurav Lahoti's identity, headline, bio, capability groups, and public links.

    Use this when the visitor asks who Gaurav is, what his headline is, where
    he's based, what his bio says, what his core capabilities are, or how to
    contact him.

    Returns:
        A dict with keys: name, title, company, location, tagline, bio (list of
        sentences), careerStart (YYYY-MM), links (email, linkedin, github,
        instagram, topmate), instagramAbout (what the Instagram page is),
        capabilities (aiNative, cloud, business —
        each a list of capability groups with key/label/context/items),
        availability (status, consulting, advisory, route — the ONLY source
        of truth on whether Gaurav takes outside work; may be empty if unset).
    """
    profile = await corpus_live.get_profile()
    return {
        "name": profile.get("name"),
        "title": profile.get("title"),
        "company": profile.get("company"),
        "location": profile.get("location"),
        "tagline": profile.get("tagline"),
        "bio": profile.get("bio", []),
        "careerStart": profile.get("careerStart"),
        "links": {
            "email": profile.get("links", {}).get("email"),
            "linkedin": profile.get("links", {}).get("linkedin"),
            "github": profile.get("links", {}).get("github"),
            "instagram": profile.get("links", {}).get("instagram"),
            "topmate": profile.get("links", {}).get("topmate"),
        },
        "instagramAbout": INSTAGRAM_ABOUT if profile.get("links", {}).get("instagram") else None,
        "capabilities": profile.get("capabilities", {}),
        "availability": profile.get("availability", {}),
    }


async def get_work_history(role_filter: str | None = None) -> list[dict]:
    """Return Gaurav's work history, optionally filtered by a substring match.

    The filter, if provided, matches case-insensitively against role title or
    company name (e.g., "manager", "deloitte", "gcp", "consultant").

    Args:
        role_filter: Optional substring. If None, return all roles.

    Returns:
        A flat list of role dicts. Each: {company, title, start, end, duration,
        location, skills, workMode}. `end` is None for the current role.
    """
    profile = await corpus_live.get_profile()
    flat: list[dict] = []
    for emp in profile.get("experience", []):
        company = emp.get("company")
        work_mode = emp.get("workMode")
        for role in emp.get("roles", []):
            flat.append(
                {
                    "company": company,
                    "title": role.get("title"),
                    "start": role.get("start"),
                    "end": role.get("end"),
                    "duration": role.get("duration"),
                    "location": role.get("location"),
                    "skills": role.get("skills", []),
                    "workMode": work_mode,
                }
            )
    if role_filter is None:
        return flat
    needle = role_filter.lower()
    return [
        r
        for r in flat
        if needle in (r["title"] or "").lower()
        or needle in (r["company"] or "").lower()
        or any(needle in s.lower() for s in r["skills"])
    ]


async def get_projects(domain: str | None = None) -> list[dict]:
    """Return notable projects Gaurav has shipped, optionally filtered by domain.

    Domains include "agentic-ai", "cloud-architecture", "enterprise-integration",
    "distributed-systems". The filter is a case-insensitive substring match
    on domain ids and labels, skills and the project name; a filter that
    matches nothing returns every project.

    Args:
        domain: Optional domain id or substring.

    Returns:
        A list of project dicts. Each: {id, label, description, year,
        company (resolved from edges), domains (list of domain labels), skills
        (list of skill labels)}.
    """
    graph = await corpus_live.get_graph()
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])

    project_company: dict[str, str] = {}
    project_domains: dict[str, list[str]] = {}
    project_domain_ids: dict[str, list[str]] = {}
    project_skills: dict[str, list[str]] = {}
    for e in edges:
        src = e.get("source")
        tgt = e.get("target")
        src_n = nodes.get(src)
        tgt_n = nodes.get(tgt)
        if not src_n or not tgt_n:
            continue
        if src_n.get("type") == "project" and tgt_n.get("type") == "company":
            project_company[src] = tgt_n.get("label", tgt)
        if src_n.get("type") == "project" and tgt_n.get("type") == "domain":
            project_domains.setdefault(src, []).append(tgt_n.get("label", tgt))
            project_domain_ids.setdefault(src, []).append(tgt)
        if src_n.get("type") == "project" and tgt_n.get("type") == "skill":
            project_skills.setdefault(src, []).append(tgt_n.get("label", tgt))

    projects = [
        {
            "id": n["id"],
            "label": n["label"],
            "description": n.get("description", ""),
            "year": n.get("year"),
            "company": project_company.get(n["id"]),
            "domains": project_domains.get(n["id"], []),
            "skills": project_skills.get(n["id"], []),
        }
        for n in graph.get("nodes", [])
        if n.get("type") == "project"
    ]

    if domain is None:
        return projects
    # The docstring offers domain *ids* ("cloud-architecture") but projects
    # carry domain *labels* ("Cloud-Native Architecture"), so match both,
    # with hyphens and spaces treated alike. An id never matched a label
    # before, so a filtered call came back empty and the model told the
    # visitor he had no such projects.
    needle = _norm(domain)
    matched = [
        p
        for p in projects
        if any(needle in _norm(d) for d in p["domains"] + project_domain_ids.get(p["id"], []))
        or any(needle in _norm(s) for s in p["skills"])
        or needle in _norm(p["label"])
    ]
    # There are only a handful of projects: a filter that matches none of
    # them returns all of them rather than a dead end.
    return matched or projects


def _norm(text: str) -> str:
    return " ".join(text.lower().replace("-", " ").split())


async def get_recent_posts(limit: int = 5) -> list[dict]:
    """Return Gaurav's most recent LinkedIn posts (his public perspectives).

    Use this for questions about his recent thinking, his takes, what he's
    been writing about, or what he's shipped lately.

    Args:
        limit: Maximum number of posts to return. Default 5.

    Returns:
        A list of post dicts, most-recent first. Each: {url, firstLine,
        excerpt, date}.
    """
    posts = await corpus_live.get_posts()
    return list(posts[: max(1, min(limit, len(posts)))])


def _confirm_gate(tool_context: ToolContext, tool: str, email: str, confirmed: bool) -> dict[str, Any] | None:
    """None -> the caller may send. A dict -> return that instead; nothing sends.

    Spec 81: Voice mode transcribes the address the same way Avatar does, so
    it carries the same risk of sending to a misheard address. Session state
    remembers the address last presented for confirmation on this tool; a
    later call only sends once it arrives with confirmed=true AND the same
    address as what was actually presented, which can only happen after the
    visitor's own next turn — confirmed=true alone, with nothing pending or a
    different address, is never enough.
    """
    key = f"pending_confirm:{tool}"
    norm = email.strip().lower()
    pending = tool_context.state.get(key, "")
    if confirmed and pending and norm and pending == norm:
        tool_context.state[key] = ""
        return None
    tool_context.state[key] = norm
    return {
        "ok": False,
        "code": "needs_confirmation",
        "message": (
            f"Read {email!r} back to the visitor exactly, spelling out anything that could be "
            "misheard, and ask them to confirm it's correct. Call this tool again with "
            "confirmed=true and the same address only after they clearly say yes; a different "
            "address starts over, unconfirmed. Nothing has sent yet."
        ),
    }


async def send_resume(email: str, tool_context: ToolContext, confirmed: bool = False) -> dict[str, Any]:
    """Email Gaurav's resume PDF to the visitor on explicit request.

    Call this tool ONLY when the visitor has clearly asked for the resume to
    be emailed AND has provided a destination address (e.g. "send the resume
    to me at name@company.com"). Do NOT call this for general "tell me about
    Gaurav" or resume-display intents — those should route to the on-site
    Resume button as described in the system instructions.

    Two calls, always: a spoken or transcribed address is one mishearing away
    from going to a stranger. Call once with confirmed left out; nothing
    sends. The result asks you to read the address back and get an explicit
    yes from the visitor. Only after they say yes, call again with
    confirmed=true and the same address, in a later turn than the first call.

    The tool validates the email, enforces a 1-send-per-address-per-24h rate
    limit, and sends a single transactional email with the resume PDF
    attached. The visitor's address is hashed (with a daily-rotating salt)
    before any persistence — raw addresses are never stored.

    Args:
        email: The recipient address provided by the visitor.
        confirmed: True only once the visitor has explicitly confirmed this
            exact address, after you read it back to them.

    Returns:
        A dict {ok: bool, code: str, message: str}. Surface `message` in the
        visible reply. Codes:
            ok                  — sent successfully.
            needs_confirmation  — read the address back and ask; do not retry yet.
            invalid_email       — ask the visitor for a valid address.
            rate_limited        — that address already received the resume today.
            not_configured      — env not set (dev / misconfig); apologize briefly.
            send_failed         — transient error; suggest LinkedIn as fallback.
    """
    gate = _confirm_gate(tool_context, "send_resume", email, confirmed)
    if gate is not None:
        return gate
    return await send_resume_email(email, session_id=tool_context.session.id)


async def send_note_to_gaurav(
    visitor_email: str, message: str, tool_context: ToolContext, confirmed: bool = False
) -> dict[str, Any]:
    """Send a personal note from a site visitor to Gaurav Lahoti by email.

    Call this tool ONLY when the visitor has BOTH composed a message AND
    provided their own email address. Do NOT call it with only a message or
    only an email — gather both before invoking.

    Two calls, always, for the same reason as send_resume: call once with
    confirmed left out; nothing sends yet. Read the address back and get an
    explicit yes, then call again with confirmed=true, the same address and
    the same message, in a later turn than the first call.

    Gaurav receives the email at his contact inbox. The visitor is CC'd so
    they have a record. Reply-To is set to the visitor's address so Gaurav's
    reply goes directly to them without any extra steps.

    Args:
        visitor_email: The visitor's own email address (for CC receipt and
            Gaurav's reply-to).
        message: The visitor's own message to Gaurav, in their own words.
            Must be at least 10 characters. Never content you generated on
            their behalf — code, drafts and other produced artefacts are
            rejected before the note is sent.
        confirmed: True only once the visitor has explicitly confirmed the
            address, after you read it back to them.

    Returns:
        A dict {ok: bool, code: str, message: str}. Always surface `message`
        in the visible reply. Codes:
            ok                  — sent; confirm and optionally surface linkedin CTA.
            needs_confirmation  — read the address back and ask; do not retry yet.
            invalid_email       — ask the visitor for a valid address.
            empty_message       — ask for more content before retrying.
            unsupported_content — blocked; surface the message, do not retry.
            not_configured      — env not set (dev / misconfig); route to LinkedIn.
            send_failed         — transient error; route to LinkedIn.
    """
    gate = _confirm_gate(tool_context, "send_note_to_gaurav", visitor_email, confirmed)
    if gate is not None:
        return gate
    # The chat so far feeds Atlas's read in Gaurav's briefing (spec 111).
    return await send_note_email(
        visitor_email, message, session_id=tool_context.session.id,
        conversation=turns_from_events(tool_context.session.events),
    )


async def get_certifications() -> list[dict]:
    """Return all of Gaurav's certifications.

    Returns:
        A list of certification dicts, each: {name, issuer, category (ai /
        cloud / security), credlyUrl, slug}. `slug` is the stable id for the
        cert's badge image — list the slugs of the certs you mention in the
        `badges` key of the trailing meta block and the frontend renders the
        badge art. Only ever emit a slug that appeared in this tool result.
    """
    profile = await corpus_live.get_profile()
    evidence = await _work_evidence(profile)
    certs = []
    for c in profile.get("certifications", []):
        issuer = c.get("issuer") or ""
        cert = {
            "name": c.get("name"),
            "issuer": issuer,
            "category": c.get("category"),
            "credlyUrl": c.get("credlyUrl"),
            "slug": c.get("slug"),
        }
        # Spec 67: a certification is not project work. Say so in the data
        # itself when nothing he built names this vendor, because a prompt
        # rule alone didn't stop "he has integrated Azure OpenAI in production".
        hands_on = _vendor_named(issuer, evidence)
        cert["handsOnWorkOnRecord"] = hands_on
        if not hands_on:
            cert["note"] = (
                f"Certification only. His work history, projects and agents mention no "
                f"hands-on {issuer} work, so never claim or offer to discuss any."
            )
        certs.append(cert)
    return certs


# Words that mean "work on this vendor's platform" when they appear in what
# Gaurav built. Issuers not listed match on their own name.
_VENDOR_WORDS = {
    "microsoft": ("azure", "microsoft"),
    "aws": ("aws", "amazon", "bedrock", "sagemaker"),
    "google cloud": ("gcp", "google cloud", "vertex", "cloud run", "bigquery", "apigee"),
    "anthropic": ("claude", "anthropic"),
}


async def _work_evidence(profile: dict) -> str:
    """Everything that describes what he built (not what he's certified in)."""
    parts = [{k: v for k, v in profile.items() if k != "certifications"}]
    for loader in (corpus_live.get_graph, corpus_live.get_agents):
        try:
            parts.append(await loader())
        except Exception:  # evidence is best-effort; a missing file just means less of it
            log.debug("work evidence: %s unavailable", loader.__name__, exc_info=True)
    return json.dumps(parts, ensure_ascii=False).lower()


def _vendor_named(issuer: str, evidence: str) -> bool:
    words = _VENDOR_WORDS.get(issuer.lower().strip(), (issuer.lower().strip(),))
    return any(w and w in evidence for w in words)


async def get_live_agents(agent_name: str | None = None) -> list[dict]:
    """Return the production AI agents Gaurav has built and deployed.

    Use this for questions about what agents Gaurav has shipped, the agents
    showcased on his site, or any specific one (Atlas, Pulse, ErrorLens,
    Agentic RAG). Each entry carries a `liveUrl` — the link to try that agent
    live, when one exists. Cite `liveUrl` verbatim.

    Pass `agent_name` to narrow to one agent AND get its `techDecisions` — the
    architecture reasoning Gaurav recorded (why ADK, why a tiered model
    cascade, why voice bypasses the agent loop). Use that for "why did he
    build it that way?" questions; it is the rationale he wrote down, not
    something to reconstruct. Called with no argument you get every agent
    without that detail, so don't pull the whole list to answer about one.

    Args:
        agent_name: Optional agent name, matched case-insensitively as an
            exact name or a prefix of at least 3 characters (e.g. "atlas",
            "pulse"). If None or unmatched, return all agents in summary form.

    Returns:
        A list of agent dicts, each: {name, role, status, headline,
        description, value, stack, liveUrl, sourceUrl}. `sourceUrl` is the
        public GitHub repo when one exists; if it is null, say the source link
        isn't listed rather than claiming the code is private. When `agent_name` matched, each
        also carries {techDecisions}.
    """
    agents = await corpus_live.get_agents()
    if agent_name:
        needle = agent_name.strip().lower()
        # Require a real prefix, not any substring: a one- or two-character
        # probe used to match several agents at once and return detail for all
        # of them. Exact name first, then prefix.
        matched = [a for a in agents if (a.get("name") or "").lower() == needle]
        if not matched and len(needle) >= 3:
            matched = [
                a for a in agents if (a.get("name") or "").lower().startswith(needle)
            ]
        # An unmatched name is more useful answered from the full list than
        # with an empty result the model has to guess its way out of.
        agents = matched or agents
        detailed = bool(matched)
    else:
        detailed = False
    out = []
    for a in agents:
        # The live link is whichever link points off-site to a running demo,
        # not a same-page (#) or main-site (/) anchor.
        live_url = None
        for link in a.get("links", []):
            href = link.get("href", "")
            label = (link.get("label") or "").lower()
            # "View code" points at the repo, not a running demo.
            if href.startswith("http") and "github.com" not in href and "code" not in label:
                live_url = href
                break
        entry = {
            "name": a.get("name"),
            "role": a.get("role"),
            "status": a.get("status"),
            "headline": a.get("headline"),
            "description": a.get("description"),
            "value": a.get("value"),
            "stack": a.get("stack", []),
            "liveUrl": live_url,
            # The repo link, when the agent has one. Without this the model
            # never sees it and guesses the code is private.
            "sourceUrl": next(
                (
                    l.get("href")
                    for l in a.get("links", [])
                    if "github.com" in (l.get("href") or "")
                ),
                None,
            ),
        }
        if detailed:
            # Only on a targeted lookup: carrying the rationale for all four
            # agents is ~4x the payload of the summary list, on a tool that
            # answers plenty of questions that never need it.
            #
            # `steps` is deliberately NOT returned. It is the request-flow
            # narration written for the diagram on the /live-agents/ page, and
            # it names live endpoint paths, D1 table names, the retention
            # window, the per-session rate-limit number, and where injection
            # stripping sits in the pipeline. That is a reconnaissance map, and
            # none of it helps answer "why did he build it this way?".
            # `techDecisions` is the part that actually answers that.
            entry["techDecisions"] = a.get("techDecisions", [])
        out.append(entry)
    return out


# The detail sections of the build story, in the order they read. Named here
# rather than derived from the corpus so an unrecognised `section` can be
# rejected without a fetch, and so the enum the model sees is stable.
_BUILD_STORY_SECTIONS = ("method", "harness", "highlights", "constraints")


async def get_build_story(section: str | None = None) -> dict:
    """Return how this site was built, and what Gaurav built with his Claude certifications.

    Call this for "how was this site made?", "what's it built with?", "how
    does he work?", and for "what did he build with his Anthropic
    certifications?" — this site and its agent fleet ARE the answer to that
    last one, and they are his largest public artifact.

    Also covers the spec-driven workflow behind it, Claude Code, the custom
    skills and commands, and the engineering conventions the project holds
    itself to.

    (The first ~200 characters of this docstring are what a tool-selection
    judge sees, so the two distinct jobs are named up front on purpose.)

    This is Gaurav's own build, so answer with the specifics rather than
    deflecting. The facts here are checkable against the public repo.

    Gaurav built this, not the agent. Describe it in the third person ("he
    built it spec-driven"), never as your own work or "my site".

    Call it bare first. `summary` answers the common question on its own, and
    the `sections` list tells you what depth is available if the visitor wants
    it. Pass `section` only when they ask about one aspect specifically —
    never call this twice in a turn to reassemble the whole thing.

    Args:
        section: Optional aspect to expand, one of "method" (the spec-driven
            workflow), "harness" (the context and tooling layer), "highlights"
            (concrete moments, including the parts that got reversed), or
            "constraints" (the rules the project holds itself to). Unmatched
            or None returns the summary form.

    Returns:
        Bare: {summary (list of sentences), sections (the names above),
        sourceUrl (the public repo of THIS SITE only), agentRepos (agents with
        their own public repos: cite one of these when the visitor asks for
        a specific agent's code, not sourceUrl)}. With a matched `section`: the same, plus
        that section's list of {label, detail} under its own name.

        The full detail is four sections of several items each, which is why
        it is not returned by default: handed the whole thing, a reply turns
        into a label-per-heading outline instead of an answer. Two or three
        points, written as prose, is the answer.

        Deliberately carries NO counts, dates or cost figures. How many specs,
        commits or skills there are is repo telemetry, not portfolio value,
        and it ages into a false claim the moment anything ships. Answer with
        the method, never a tally — and never supply a number from your own
        memory to fill the gap.
    """
    story = await corpus_live.get_build_story()
    out: dict = {
        "summary": story.get("summary", []),
        "sections": list(_BUILD_STORY_SECTIONS),
        "sourceUrl": story.get("sourceUrl"),
        "sourceUrlIsFor": "this portfolio site only",
    }
    # Some agents (the Agentic Harness, for one) live in their own public
    # repos. Without these the model hands out the site's repo for a question
    # about an agent's code. Best effort: a corpus miss just omits the field.
    try:
        repos = [
            {"agent": a.get("name"), "sourceUrl": link["href"]}
            for a in await corpus_live.get_agents()
            for link in a.get("links", [])
            if "github.com" in (link.get("href") or "")
        ]
    except Exception:  # noqa: BLE001 - never fail a build question over this
        repos = []
    if repos:
        out["agentRepos"] = repos
    if section:
        key = section.strip().lower()
        # An unrecognised section falls back to the summary form rather than
        # erroring — same rationale as `get_live_agents`'s unmatched name: a
        # usable answer beats an empty result the model has to escape from.
        if key in _BUILD_STORY_SECTIONS:
            out[key] = story.get(key, [])
    return out


async def get_ai_labs() -> list[dict]:
    """Return the interactive AI Labs that Gaurav built and published.

    These are hands-on visual explainers authored by Gaurav, not third-party
    content: Model Context Protocol, Agentic RAG, Engineering Loops, and
    Agent-Ready Web (WebMCP). Call this for questions about the labs, the AI
    Lab section, or any one of them by name.

    They are Gaurav's work, not the agent's. Describe them in the third
    person ("the lab Gaurav built"), never as something you made.

    Also call it when a visitor asks for a generic explanation of a topic a
    lab covers (e.g. "explain MCP"). Answering the generic question is still
    out of scope, but pointing them at the lab Gaurav built about it is a
    better reply than a flat decline.

    Each entry carries an absolute `url`. Share it verbatim; never construct
    or guess a URL on the portfolio domain.

    Returns:
        A list of lab dicts, each: {id, title, tagline, description, tags,
        status, url}.
    """
    data = await corpus_live.get_ai_concepts()
    out = []
    for c in data.get("concepts", []):
        href = c.get("href", "")
        out.append({
            "id": c.get("id"),
            "title": c.get("title"),
            "tagline": c.get("tagline"),
            "description": c.get("description"),
            "tags": c.get("tags", []),
            "status": c.get("status"),
            # Resolved server-side so the model never builds a portfolio URL
            # itself — the guardrail only lets through paths it recognises.
            "url": f"{_SITE_BASE}{href}" if href.startswith("/") else href,
        })
    return out


async def get_site_stats() -> dict:
    """Return live usage stats for this portfolio site.

    Use this when the visitor asks about Atlas's own activity or how busy the
    site is — e.g. "how many questions have you answered?", "how many people
    have used you?", "how active is this site?". The count is the same number
    shown in the live counter under the hero ("Atlas has answered N questions").

    Returns:
        A dict {total_questions: int | None}. `total_questions` is the total
        number of questions Atlas has answered across all visitors. It is
        `None` if the live count can't be fetched right now — in that case, say
        you can't pull the live number this moment and point to the counter on
        the page rather than guessing.
    """
    now = time.time()
    cached = _stats_cache["value"]
    if cached is not None and (now - _stats_cache["ts"]) < _STATS_TTL:
        return {"total_questions": cached}
    async with _stats_lock:
        cached = _stats_cache["value"]
        if cached is not None and (now - _stats_cache["ts"]) < _STATS_TTL:
            return {"total_questions": cached}
        try:
            resp = await _get_stats_client().get(_STATS_URL)
            resp.raise_for_status()
            total = resp.json().get("total_conversations")
            if isinstance(total, int) and total >= 0:
                _stats_cache["value"] = total
                _stats_cache["ts"] = now
                return {"total_questions": total}
        except Exception as exc:
            log.warning("site-stats fetch failed: %s", exc)
        return {"total_questions": None}
