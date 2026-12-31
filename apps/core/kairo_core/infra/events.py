"""Event delivery between modules, and between copies of core when Redis is used.

Delivery is best effort: the database is the source of truth, and clients fetch
what they missed after reconnecting.
"""

import asyncio
import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = structlog.get_logger(__name__)

Event = dict[str, Any]
Handler = Callable[[Event], Awaitable[None]]
Unsubscribe = Callable[[], Awaitable[None]]

USERS_CHANNEL = "users:events"

_POLL_SECONDS = 1.0
_RETRY_SECONDS = 1.0


def room_channel(room_id: int) -> str:
    return f"room:{room_id}:events"


async def publish_server_changed(events: "EventBus", user_id: int | None = None) -> None:
    """Make connections check their access again, and apps load the server's state again.

    With a user ID, only that person's.
    """
    await events.publish(USERS_CHANNEL, {"event": "server_changed", "user_id": user_id})


class EventBus(Protocol):
    async def publish(self, channel: str, event: Event) -> None: ...

    async def subscribe(self, channel: str, handler: Handler) -> Unsubscribe: ...

    async def close(self) -> None: ...


class _HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def add(self, channel: str, handler: Handler) -> bool:
        """Register a handler; return True if it is the channel's first."""
        self._handlers[channel].append(handler)
        return len(self._handlers[channel]) == 1

    def remove(self, channel: str, handler: Handler) -> bool:
        """Remove a handler; return True if the channel has none left."""
        handlers = self._handlers.get(channel, [])
        if handler not in handlers:
            return False
        handlers.remove(handler)
        if handlers:
            return False
        del self._handlers[channel]
        return True

    async def dispatch(self, channel: str, event: Event) -> None:
        for handler in list(self._handlers.get(channel, [])):
            try:
                await handler(event)
            except Exception:
                logger.exception("event_handler_failed", channel=channel)

    def clear(self) -> None:
        self._handlers.clear()


class LocalEventBus:
    """In-process delivery for a single copy of core."""

    def __init__(self) -> None:
        self._registry = _HandlerRegistry()

    async def publish(self, channel: str, event: Event) -> None:
        await self._registry.dispatch(channel, event)

    async def subscribe(self, channel: str, handler: Handler) -> Unsubscribe:
        self._registry.add(channel, handler)

        async def unsubscribe() -> None:
            self._registry.remove(channel, handler)

        return unsubscribe

    async def close(self) -> None:
        self._registry.clear()


class RedisEventBus:
    """Redis pub/sub delivery shared by every copy of core."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._pubsub = redis.pubsub(ignore_subscribe_messages=True)
        self._registry = _HandlerRegistry()
        self._lock = asyncio.Lock()
        self._listener: asyncio.Task[None] | None = None

    async def publish(self, channel: str, event: Event) -> None:
        try:
            await self._redis.publish(channel, json.dumps(event))
        except RedisError:
            # The change is already saved, so failing the request would mislead the caller.
            logger.exception("event_publish_failed", channel=channel)

    async def subscribe(self, channel: str, handler: Handler) -> Unsubscribe:
        async with self._lock:
            if self._registry.add(channel, handler):
                try:
                    await self._pubsub.subscribe(channel)
                except RedisError:
                    self._registry.remove(channel, handler)
                    raise
            if self._listener is None:
                self._listener = asyncio.create_task(self._listen())

        async def unsubscribe() -> None:
            async with self._lock:
                if self._registry.remove(channel, handler):
                    try:
                        await self._pubsub.unsubscribe(channel)
                    except RedisError:
                        logger.warning("event_unsubscribe_failed", channel=channel)

        return unsubscribe

    async def _listen(self) -> None:
        while True:
            try:
                # Between the last unsubscribe and the next subscribe there is nothing to read.
                if not self._pubsub.subscribed:
                    await asyncio.sleep(_POLL_SECONDS / 20)
                    continue
                message = await self._pubsub.get_message(timeout=_POLL_SECONDS)
                if message and message["type"] == "message":
                    await self._registry.dispatch(message["channel"], json.loads(message["data"]))
            except RedisError:
                logger.warning("event_listener_disconnected")
                await asyncio.sleep(_RETRY_SECONDS)
            except ValueError:
                logger.exception("event_malformed")

    async def close(self) -> None:
        if self._listener:
            self._listener.cancel()
            await asyncio.gather(self._listener, return_exceptions=True)
        await self._pubsub.aclose()
        self._registry.clear()
