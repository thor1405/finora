"""Sliding-window rate limiting.

``InMemoryRateLimiter`` is used for single-process deployments (e.g. a
Raspberry Pi) and tests. ``RedisRateLimiter`` is used automatically when
``FINORA_REDIS_URL`` is configured, so limits hold across multiple workers.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from fastapi import HTTPException, status

from app.core.config import get_settings


@dataclass(frozen=True)
class RateLimit:
    limit: int
    window_seconds: int

    @classmethod
    def parse(cls, spec: str) -> RateLimit:
        """Parse ``"<limit>/<seconds>"``."""
        limit, window = spec.split("/", 1)
        return cls(int(limit), int(window))


class RateLimiter(Protocol):
    def hit(self, key: str, rule: RateLimit) -> tuple[bool, int]:
        """Record a hit; return ``(allowed, retry_after_seconds)``."""

    def reset(self, key: str | None = None) -> None: ...


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, rule: RateLimit) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            cutoff = now - rule.window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= rule.limit:
                retry_after = int(bucket[0] + rule.window_seconds - now) + 1
                return False, max(retry_after, 1)
            bucket.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


class RedisRateLimiter:  # pragma: no cover - exercised in Docker deployments
    def __init__(self, url: str) -> None:
        import redis  # optional dependency

        self._redis = redis.Redis.from_url(url)

    def hit(self, key: str, rule: RateLimit) -> tuple[bool, int]:
        now = time.time()
        rkey = f"finora:rl:{key}"
        pipe = self._redis.pipeline()
        pipe.zremrangebyscore(rkey, 0, now - rule.window_seconds)
        pipe.zcard(rkey)
        _, count = pipe.execute()
        if count >= rule.limit:
            oldest = self._redis.zrange(rkey, 0, 0, withscores=True)
            retry = int(oldest[0][1] + rule.window_seconds - now) + 1 if oldest else rule.window_seconds
            return False, max(retry, 1)
        pipe = self._redis.pipeline()
        pipe.zadd(rkey, {f"{now}": now})
        pipe.expire(rkey, rule.window_seconds)
        pipe.execute()
        return True, 0

    def reset(self, key: str | None = None) -> None:
        if key is not None:
            self._redis.delete(f"finora:rl:{key}")


@lru_cache
def get_rate_limiter() -> RateLimiter:
    url = get_settings().redis_url
    return RedisRateLimiter(url) if url else InMemoryRateLimiter()


def enforce(key: str, spec: str) -> None:
    """Raise HTTP 429 if ``key`` exceeds the rule described by ``spec``."""
    if not get_settings().rate_limit_enabled:
        return
    allowed, retry_after = get_rate_limiter().hit(key, RateLimit.parse(spec))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "rate_limited", "message": "Too many attempts. Please wait and try again."},
            headers={"Retry-After": str(retry_after)},
        )
