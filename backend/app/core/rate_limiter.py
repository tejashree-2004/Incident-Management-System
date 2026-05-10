"""
Rate Limiter – Token Bucket algorithm.

Applied to the /ingest endpoint to prevent cascading failures.
"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict

from app.core.config import get_settings

settings = get_settings()


class TokenBucket:
    """Per-key token bucket for rate limiting."""

    def __init__(self, rate: int, capacity: int) -> None:
        self._rate = rate          # tokens added per second
        self._capacity = capacity  # max burst
        self._buckets: dict[str, tuple[float, float]] = defaultdict(
            lambda: (float(capacity), time.monotonic())
        )
        self._lock = asyncio.Lock()

    async def consume(self, key: str, tokens: int = 1) -> bool:
        """Returns True if request is allowed, False if rate-limited."""
        async with self._lock:
            current_tokens, last_refill = self._buckets[key]
            now = time.monotonic()
            elapsed = now - last_refill
            refilled = min(self._capacity, current_tokens + elapsed * self._rate)

            if refilled >= tokens:
                self._buckets[key] = (refilled - tokens, now)
                return True
            else:
                self._buckets[key] = (refilled, now)
                return False


# Global rate limiter: per client IP, 5000 signals/sec burst of 10000
_rate_limiter: TokenBucket | None = None


def get_rate_limiter() -> TokenBucket:
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = TokenBucket(
            rate=settings.rate_limit_per_second,
            capacity=settings.rate_limit_per_second * 2,
        )
    return _rate_limiter
