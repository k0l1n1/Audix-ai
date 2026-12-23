"""Pure ASGI sliding-window rate limiter (zero response buffering for streaming/SSE)."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import defaultdict, deque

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
ip_ceiling_limiter = SlidingWindowLimiter(max(settings.rate_limit_per_minute * 4, 480) if settings.rate_limit_per_minute > 0 else 0)
auth_limiter = SlidingWindowLimiter(settings.auth_rate_limit_per_minute)


def _header_value(headers: list[tuple[bytes, bytes]], name: bytes) -> str:
    for key, value in headers:
        if key.lower() == name:
            return value.decode("latin-1")
    return ""


async def _send_too_many(send, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"retry-after", b"60"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class RateLimitMiddleware:
    """Pure ASGI rate limiter so streaming audio and SSE are never buffered."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        if not path.startswith(settings.api_prefix) or path.endswith("/health"):
            await self.app(scope, receive, send)
            return

        client_info = scope.get("client")
        client = client_info[0] if client_info else "unknown"
        headers = scope.get("headers") or []

        if path in {f"{settings.api_prefix}/auth/login", f"{settings.api_prefix}/auth/register"}:
            if not auth_limiter.allow(f"auth:{client}"):
                await _send_too_many(send, "Too many sign-in attempts. Wait a minute and try again.")
                return

        auth = _header_value(headers, b"authorization")
        if auth:
            digest = hashlib.sha256(auth.encode("utf-8")).hexdigest()[:16]
            key = f"{client}:{digest}"
            # Prevent spoofed Authorization headers from bypassing per-IP limits.
            if limiter.limit > 0:
                ip_ceiling_limiter.limit = max(limiter.limit * 4, 480)
                if not ip_ceiling_limiter.allow(f"ip:{client}"):
                    await _send_too_many(send, "Too many requests. Slow down and try again shortly.")
                    return
        else:
            key = client

        if not limiter.allow(key):
            await _send_too_many(send, "Too many requests. Slow down and try again shortly.")
            return

        await self.app(scope, receive, send)
