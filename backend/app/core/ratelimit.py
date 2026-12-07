"""In-process token bucket. Needs a shared store (Redis) if the API runs on more than one instance."""
from __future__ import annotations

import threading
import time

from starlette.requests import Request

from app.core.errors import AppError


def client_ip(request: Request) -> str:
    # Behind nginx, uvicorn's --proxy-headers sets this from X-Forwarded-For, which nginx overwrites.
    return request.client.host if request.client else "-"


class RateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, per_minute: int) -> None:
        now = time.monotonic()
        rate = per_minute / 60.0
        with self._lock:
            tokens, last = self._buckets.get(key, (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - last) * rate)
            if tokens < 1.0:
                raise AppError(429, "rate_limited", "Too many requests. Try again shortly.")
            self._buckets[key] = (tokens - 1.0, now)
            if len(self._buckets) > 50_000:  # bound memory under key-spraying
                cutoff = now - 600
                self._buckets = {k: v for k, v in self._buckets.items() if v[1] > cutoff}

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


limiter = RateLimiter()
