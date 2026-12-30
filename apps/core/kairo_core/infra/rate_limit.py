"""Limits on repeated attempts, shared between copies of core when Redis is used."""

import time
from typing import Protocol

from redis.asyncio import Redis

from kairo_core.errors import TooManyRequestsError

_MAX_LOCAL_KEYS = 10_000


class RateLimiter(Protocol):
    async def count(self, key: str, window_seconds: int) -> int:
        """Count one attempt; return how many there were in the current window."""
        ...

    async def forget(self, key: str) -> None: ...


class LocalRateLimiter:
    """For a single copy of core."""

    def __init__(self) -> None:
        self._windows: dict[str, tuple[float, int]] = {}

    async def count(self, key: str, window_seconds: int) -> int:
        now = time.monotonic()
        if len(self._windows) >= _MAX_LOCAL_KEYS:
            self._windows = {k: v for k, v in self._windows.items() if v[0] > now}
        ends_at, attempts = self._windows.get(key, (0.0, 0))
        if ends_at <= now:
            ends_at, attempts = now + window_seconds, 0
        self._windows[key] = (ends_at, attempts + 1)
        return attempts + 1

    async def forget(self, key: str) -> None:
        self._windows.pop(key, None)


class RedisRateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def count(self, key: str, window_seconds: int) -> int:
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.set(_key(key), 0, ex=window_seconds, nx=True)
            pipeline.incr(_key(key))
            _, attempts = await pipeline.execute()
        return attempts

    async def forget(self, key: str) -> None:
        await self._redis.delete(_key(key))


def _key(key: str) -> str:
    return f"attempts:{key}"


async def limit_attempts(
    limiter: RateLimiter, key: str, *, attempts: int, window_seconds: int
) -> None:
    """Count an attempt, and raise if there were too many."""
    if await limiter.count(key, window_seconds) > attempts:
        raise TooManyRequestsError("Too many attempts, please try again later")
