"""Atlas knows Gaurav's Instagram page (2026-12-08 bug: it didn't)."""
import asyncio

from app import api, corpus_live, guardrails, tools


def test_get_profile_returns_instagram(monkeypatch):
    async def fake_profile():
        return {"name": "Gaurav Lahoti",
                "links": {"linkedin": "https://www.linkedin.com/in/glahoti/",
                          "instagram": "https://www.instagram.com/agentsdecoded/"}}
    monkeypatch.setattr(corpus_live, "get_profile", fake_profile)
    out = asyncio.run(tools.get_profile())
    assert out["links"]["instagram"] == "https://www.instagram.com/agentsdecoded/"
    assert "AI Agents Decoded" in out["instagramAbout"]


def test_instagram_link_survives_the_url_filter():
    text = "His page is https://www.instagram.com/agentsdecoded/ for short videos."
    assert guardrails._strip_disallowed_urls(text) == text


def test_instagram_citation_is_kept():
    raw = '{"citations":[{"id":1,"url":"https://www.instagram.com/agentsdecoded/","label":"Instagram: AI Agents Decoded"}]}'
    cites = api._parse_meta(raw)[0]
    assert cites == [{"id": 1, "url": "https://www.instagram.com/agentsdecoded/", "label": "Instagram: AI Agents Decoded"}]


def test_invented_instagram_handle_is_corrected():
    """Live 2026-12-08: the model wrote /aiagentsdecoded/ from the page name."""
    text = "See https://www.instagram.com/aiagentsdecoded/ for videos."
    assert guardrails._strip_disallowed_urls(text) == "See https://www.instagram.com/agentsdecoded/ for videos."
    assert guardrails.canonical_instagram("https://instagram.com/agentsdecoded") == "https://instagram.com/agentsdecoded"
    assert guardrails.canonical_instagram("https://www.instagram.com/agentsdecoded/reel/abc/") == "https://www.instagram.com/agentsdecoded/reel/abc/"
    assert guardrails.canonical_instagram("https://www.instagram.com/someoneelse/") == guardrails.INSTAGRAM_URL
    raw = '{"citations":[{"id":1,"url":"https://www.instagram.com/aiagentsdecoded/","label":"Instagram: AI Agents Decoded"}]}'
    assert api._parse_meta(raw)[0][0]["url"] == guardrails.INSTAGRAM_URL
