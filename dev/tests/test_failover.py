"""Copies are stopped during a chat, and no message may be lost or doubled."""

import asyncio
import contextlib
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from conftest import REDIS_URL

from chat_client import ChatClient
from stack import Service, Stack

PEOPLE = 6
MESSAGES_EACH = 40
PAUSE = 0.1


@contextlib.asynccontextmanager
async def _people(stack: Stack) -> AsyncIterator[list[ChatClient]]:
    people = [ChatClient(stack.core_url, stack.gateway_url) for _ in range(PEOPLE)]
    for person in people:
        await person.join()
        person.start()
    await _until(lambda: all(person.connections for person in people))
    try:
        yield people
    finally:
        for person in people:
            await person.stop()


async def _until(condition: Callable[[], bool], timeout: float = 25) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "took too long"
        await asyncio.sleep(0.05)


async def _chat_while(stack: Stack, disturb: Callable[[], None]) -> list[ChatClient]:
    """Let everyone talk, cause a disturbance halfway, and check what everyone received."""
    async with _people(stack) as people:

        async def talk(person: ChatClient) -> None:
            for number in range(MESSAGES_EACH):
                await person.send(f"{person.username} {number}")
                await asyncio.sleep(PAUSE)

        async def interrupt() -> None:
            await asyncio.sleep(MESSAGES_EACH * PAUSE / 3)
            await asyncio.to_thread(disturb)

        await asyncio.gather(interrupt(), *map(talk, people))
        sent = Counter(
            f"{person.username} {number}" for person in people for number in range(MESSAGES_EACH)
        )
        await _until(lambda: not any(person.has_unconfirmed for person in people))
        await _until(lambda: all(len(person.received) >= sent.total() for person in people))
        for person in people:
            received = Counter(message["content"] for message in person.received.values())
            assert received == sent
        return people


def _restart(service: Service, end: Callable[[Service], None]) -> Callable[[], None]:
    def restart() -> None:
        end(service)
        time.sleep(0.5)
        service.start()
        service.wait_until_ready()

    return restart


@pytest.mark.parametrize("end", [Service.stop, Service.kill])
async def test_a_gateway_stops(tmp_path: Path, end):
    with Stack(tmp_path, gateways=2, redis_url=REDIS_URL) as stack:
        people = await _chat_while(stack, lambda: end(stack.gateways[0]))
        assert any(person.connections > 1 for person in people), "nobody was disturbed"
        if end is Service.stop:
            codes = {code for person in people for code in person.close_codes if code}
            assert codes == {1012}
            assert "gateway stopped" in stack.gateways[0].read_log()


@pytest.mark.parametrize("end", [Service.stop, Service.kill])
async def test_the_only_core_restarts(tmp_path: Path, end):
    """Live connections stay open, and messages wait until core is back."""
    with Stack(tmp_path, redis_url=REDIS_URL) as stack:
        people = await _chat_while(stack, _restart(stack.cores[0], end))
        assert all(person.connections == 1 for person in people)


@pytest.mark.parametrize("end", [Service.stop, Service.kill])
async def test_one_of_two_cores_stops(tmp_path: Path, postgres_database, end):
    with Stack(
        tmp_path, cores=2, gateways=2, redis_url=REDIS_URL, database_url=postgres_database
    ) as stack:
        await _chat_while(stack, lambda: end(stack.cores[0]))


@pytest.mark.skipif(REDIS_URL is not None, reason="only the stand-in may be restarted")
async def test_redis_restarts(tmp_path: Path):
    """Events published meanwhile are gone, so everyone must reconnect and catch up."""
    with Stack(tmp_path) as stack:
        people = await _chat_while(stack, _restart(stack.redis, Service.kill))
        assert all(person.connections > 1 for person in people)
