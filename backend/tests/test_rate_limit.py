from __future__ import annotations

from app.core.rate_limit import SlidingWindowLimiter


def _clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr("app.core.rate_limit.time.monotonic", lambda: now["t"])
    return now


def test_limiter_blocks_after_limit_within_window(monkeypatch):
    _clock(monkeypatch)
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
    assert limiter.allow("client") is True
    assert limiter.allow("client") is True
    assert limiter.allow("client") is False


def test_limiter_prunes_stale_keys_when_full(monkeypatch):
    now = _clock(monkeypatch)
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, max_keys=2)
    assert limiter.allow("old-1") is True
    assert limiter.allow("old-2") is True
    assert limiter.allow("new-client") is False  # table is full of active clients
    now["t"] += 61
    assert limiter.allow("new-client") is True  # stale keys were removed
    assert set(limiter._hits) == {"new-client"}


def test_limiter_keeps_active_client_allowed_when_table_is_full(monkeypatch):
    _clock(monkeypatch)
    limiter = SlidingWindowLimiter(limit=5, window_seconds=60, max_keys=2)
    assert limiter.allow("a") is True
    assert limiter.allow("b") is True
    assert limiter.allow("a") is True  # known clients are never blocked by the key cap
    assert limiter.allow("c") is False
