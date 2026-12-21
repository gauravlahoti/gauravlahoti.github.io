"""A URL that ends a streamed chunk is judged once it is whole."""
import pytest

from app.guardrails import INSTAGRAM_URL, UrlTailGuard


def run(chunks):
    g = UrlTailGuard()
    return "".join(g.push(c) for c in chunks) + g.flush()


@pytest.mark.parametrize("chunks", [
    ["Check it at ", "https://www.instagram.com/aiagentsdecoded/", ".\n\n"],
    ["Check it at https://www.instagram.com/aiagent", "sdecoded/. Anything else?"],
    ["Check it at htt", "ps://www.instagram.com/aiagentsdecoded/", " ok"],
    ["Check it at https://www.instagram.com/aiagentsdecoded/"],
])
def test_wrong_instagram_handle_is_corrected_wherever_the_chunk_splits(chunks):
    out = run(chunks)
    assert "aiagentsdecoded" not in out
    assert INSTAGRAM_URL in out


def test_real_instagram_page_is_untouched():
    out = run(["See ", "https://www.instagram.com/agentsdecoded/", " now"])
    assert out == f"See {INSTAGRAM_URL} now"


def test_disallowed_host_at_the_very_end_is_removed():
    assert run(["go to ", "https://evil.example.com/x"]) == "go to (link removed)"


def test_allowed_url_split_mid_domain_survives():
    out = run(["see https://agentic-rag.gau", "ravlahoti.dev/ done"])
    assert out == "see https://agentic-rag.gauravlahoti.dev/ done"


def test_plain_text_passes_through_unchanged():
    assert run(["hello ", "there, the http protocol is fine"]) == "hello there, the http protocol is fine"
