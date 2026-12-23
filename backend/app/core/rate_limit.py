"""Small in-memory sliding-window rate limiter (per client key)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max(1, max_keys)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        """Drop keys with no hits inside the window so the table cannot grow forever."""
        stale = [key for key, bucket in self._hits.items() if not bucket or now - bucket[-1] > self.window]
        for key in stale:
            del self._hits[key]

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= self.max_keys:
                self._prune(now)
                if len(self._hits) >= self.max_keys and key not in self._hits:
                    # Table is full of active clients: reject new keys instead of growing without bound.
                    return False
            bucket = self._hits[key]
            while bucket and now - bucket[0] > self.window:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
auth_limiter = SlidingWindowLimiter(settings.auth_rate_limit_per_minute)


def _too_many(detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": detail},
        headers={"Retry-After": "60"},
    )


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limit API calls. WebSocket traffic is limited separately after auth."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith(settings.api_prefix) or path.endswith("/health"):
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        if path in {f"{settings.api_prefix}/auth/login", f"{settings.api_prefix}/auth/register"}:
            if not auth_limiter.allow(f"auth:{client}"):
                return _too_many("Too many sign-in attempts. Wait a minute and try again.")
        auth = request.headers.get("authorization", "")
        key = f"{client}:{auth[-16:]}" if auth else client
        if not limiter.allow(key):
            return _too_many("Too many requests. Slow down and try again shortly.")
        return await call_next(request)
