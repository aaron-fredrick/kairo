"""Copies are stopped during a chat, and no message may be lost or doubled."""

import time
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import REDIS_URL

from chat_client import ChatClient
from failover import chat_while
from stack import Service, Stack


async def _chat_while(stack: Stack, disturb: Callable[[], None]) -> list[ChatClient]:
    return await chat_while(stack.core_url, stack.gateway_url, disturb)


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
