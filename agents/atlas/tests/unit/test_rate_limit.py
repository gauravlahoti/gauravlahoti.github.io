

def test_site_wide_daily_chat_cap(monkeypatch):
    """Spec 113: every visitor together gets BUCKETS['chat']['site'] questions
    per UTC day; each visitor still has their own 10."""
    from app import rate_limit

    monkeypatch.setitem(rate_limit.BUCKETS, "chat", {**rate_limit.BUCKETS["chat"], "site": 3})
    lim = rate_limit.RateLimiter()
    day1 = 1_800_000_000.0  # fixed UTC timestamp
    for i in range(3):
        assert lim.check_and_record(f"s{i}", f"ip{i}", now=day1 + i) == (True, None)
    assert lim.check_and_record("s9", "ip9", now=day1 + 10) == (False, "site")
    # A denied request is not counted, and the next UTC day starts fresh.
    assert lim.check_and_record("s9", "ip9", now=day1 + 86_400) == (True, None)


def test_site_cap_only_on_chat():
    from app import rate_limit

    assert "site" in rate_limit.BUCKETS["chat"]
    assert all("site" not in v for k, v in rate_limit.BUCKETS.items() if k != "chat")
