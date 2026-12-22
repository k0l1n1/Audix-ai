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
    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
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


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limit API calls. WebSocket traffic is limited separately after auth."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith(settings.api_prefix) or path.endswith("/health"):
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        auth = request.headers.get("authorization", "")
        key = f"{client}:{auth[-16:]}" if auth else client
        if not limiter.allow(key):
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Slow down and try again shortly."},
                headers={"Retry-After": "60"},
            )
        return await call_next(request)
