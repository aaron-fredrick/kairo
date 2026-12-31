"""What several copies of core share through Redis."""

import asyncio
import os

import pytest
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis
from redis.asyncio import Redis

from kairo_core.infra.events import LocalEventBus, RedisEventBus
from kairo_core.modules.realtime import presence as presence_module
from kairo_core.modules.realtime.presence import LocalPresence, RedisPresence

# Set to a Redis database that may be emptied to run these tests on a real server.
_REDIS_URL = os.environ.get("KAIRO_TEST_REDIS_URL")

# These tests empty that database, so they must not run at the same time as each other.
pytestmark = pytest.mark.xdist_group("redis")


@pytest.fixture
async def server() -> FakeServer:
    server = FakeServer()
    redis = _connect(server)
    await redis.flushdb()
    await redis.aclose()
    return server


def _connect(server: FakeServer) -> Redis:
    if _REDIS_URL:
        return Redis.from_url(_REDIS_URL, decode_responses=True)
    return FakeRedis(server=server, decode_responses=True)


@pytest.fixture(params=["local", "redis"])
async def buses(request, server):
    """Two copies' event buses; a single copy's bus stands in for both when local."""
    if request.param == "local":
        bus = LocalEventBus()
        pair = (bus, bus)
    else:
        pair = (RedisEventBus(_connect(server)), RedisEventBus(_connect(server)))
    yield pair
    for bus in pair:
        await bus.close()


async def _settle(received: list, count: int) -> None:
    async with asyncio.timeout(5):
        while len(received) < count:  # noqa: ASYNC110 - simpler than an event per count
            await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)  # leaves time for an event too many to show up


async def test_events_reach_the_other_copy_once(buses):
    sender, receiver = buses
    received = []

    async def handle(event) -> None:
        received.append(event)

    # Leaving and returning must not add a second delivery.
    for _ in range(3):
        unsubscribe = await receiver.subscribe("room:1:events", handle)
        await unsubscribe()
    unsubscribe = await receiver.subscribe("room:1:events", handle)

    await sender.publish("room:2:events", {"n": 0})
    await sender.publish("room:1:events", {"n": 1})
    await _settle(received, 1)
    assert received == [{"n": 1}]

    await unsubscribe()
    await sender.publish("room:1:events", {"n": 2})
    await asyncio.sleep(0.05)
    assert received == [{"n": 1}]


async def test_a_failing_handler_does_not_stop_the_others(buses):
    sender, receiver = buses
    received = []

    async def fail(_event) -> None:
        raise RuntimeError("broken")

    async def handle(event) -> None:
        received.append(event)

    await receiver.subscribe("c", fail)
    await receiver.subscribe("c", handle)
    await sender.publish("c", {"n": 1})
    await _settle(received, 1)
    await sender.publish("c", {"n": 2})
    await _settle(received, 2)
    assert received == [{"n": 1}, {"n": 2}]


@pytest.mark.parametrize("kind", ["local", "redis"])
async def test_someone_leaves_with_their_last_connection(kind, server):
    first = LocalPresence() if kind == "local" else RedisPresence(_connect(server))
    second = first if kind == "local" else RedisPresence(_connect(server))
    await first.renew(7, "phone")
    await second.renew(7, "laptop")
    await second.renew(71, "desktop")
    assert await first.list_users() == {7, 71}
    assert await first.leave(7, "phone") is False
    assert await second.leave(7, "laptop") is True
    assert await first.list_users() == {71}


async def test_people_on_a_crashed_copy_disappear(server, monkeypatch):
    presence = RedisPresence(_connect(server))
    monkeypatch.setattr(presence_module, "PRESENCE_TTL_SECONDS", 1)
    await presence.renew(7, "phone")
    assert await presence.list_users() == {7}
    await asyncio.sleep(1.1)
    assert await presence.list_users() == set()
