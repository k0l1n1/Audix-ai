"""Shared thread-safe HTTP client with connection pooling for external AI/storage calls."""
from __future__ import annotations

import threading

import httpx

_lock = threading.Lock()
_client: httpx.Client | None = None


def get_http_client() -> httpx.Client:
    """Return a shared httpx.Client with keep-alive connection pooling."""
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = httpx.Client(
                    timeout=httpx.Timeout(180.0, connect=15.0),
                    limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
                )
    return _client


def close_http_client() -> None:
    """Close the shared HTTP client cleanly on app shutdown."""
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            finally:
                _client = None
