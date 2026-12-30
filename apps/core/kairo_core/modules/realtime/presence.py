"""Who is online."""

import time
from typing import Protocol

from redis.asyncio import Redis

# A copy of core that crashes cannot say goodbye, so entries expire unless renewed.
PRESENCE_TTL_SECONDS = 90

_KEY = "presence"


class Presence(Protocol):
    async def renew(self, user_id: int, connection_id: str) -> None:
        """Mark a connection as online; call again before the entry expires."""
        ...

    async def leave(self, user_id: int, connection_id: str) -> bool:
        """Remove a connection; return True if the user has no others."""
        ...

    async def list_users(self) -> set[int]: ...


class LocalPresence:
    """For a single copy of core. Connections die with the process, so nothing expires."""

    def __init__(self) -> None:
        self._connections: dict[str, int] = {}

    async def renew(self, user_id: int, connection_id: str) -> None:
        self._connections[connection_id] = user_id

    async def leave(self, user_id: int, connection_id: str) -> bool:
        self._connections.pop(connection_id, None)
        return user_id not in self._connections.values()

    async def list_users(self) -> set[int]:
        return set(self._connections.values())


class RedisPresence:
    """Shared by every copy of core. A sorted set scored by expiry time."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def renew(self, user_id: int, connection_id: str) -> None:
        now = time.time()
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.zadd(_KEY, {f"{user_id}:{connection_id}": now + PRESENCE_TTL_SECONDS})
            pipeline.zremrangebyscore(_KEY, "-inf", now)
            pipeline.expire(_KEY, PRESENCE_TTL_SECONDS)
            await pipeline.execute()

    async def leave(self, user_id: int, connection_id: str) -> bool:
        await self._redis.zrem(_KEY, f"{user_id}:{connection_id}")
        return user_id not in await self.list_users()

    async def list_users(self) -> set[int]:
        members = await self._redis.zrangebyscore(_KEY, time.time(), "+inf")
        return {int(str(member).partition(":")[0]) for member in members}
