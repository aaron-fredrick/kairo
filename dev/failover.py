"""Let six people chat, disturb the server halfway, and check that no message is lost or doubled.

    uv run --project apps/core python dev/failover.py http://localhost docker stop kairo-gateway-1

The command after the address is the disturbance. Six guests and their messages stay behind.
"""

import asyncio
import contextlib
import subprocess
import sys
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable

from chat_client import ChatClient

PEOPLE = 6
MESSAGES_EACH = 40
PAUSE = 0.1
# A server that vanishes is only noticed when it stays silent.
PATIENCE_SECONDS = 150


async def chat_while(
    core_url: str, realtime_url: str, disturb: Callable[[], None], patience: float = 25
) -> list[ChatClient]:
    """Return the people, to look at how the disturbance reached them."""
    async with _people(core_url, realtime_url, patience) as people:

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

        def received(person: ChatClient) -> Counter:
            contents = (message["content"] for message in person.received.values())
            return Counter(content for content in contents if content in sent)

        await _until(lambda: not any(person.has_unconfirmed for person in people), patience)
        await _until(lambda: all(received(p).total() >= sent.total() for p in people), patience)
        for person in people:
            assert received(person) == sent
        return people


@contextlib.asynccontextmanager
async def _people(
    core_url: str, realtime_url: str, patience: float
) -> AsyncIterator[list[ChatClient]]:
    people = [ChatClient(core_url, realtime_url) for _ in range(PEOPLE)]
    for person in people:
        await person.join()
        person.start()
    await _until(lambda: all(person.connections for person in people), patience)
    try:
        yield people
    finally:
        for person in people:
            await person.stop()


async def _until(condition: Callable[[], bool], timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "took too long"
        await asyncio.sleep(0.05)


def main(url: str, command: list[str]) -> None:
    started = time.monotonic()
    people = asyncio.run(
        chat_while(url, url, lambda: subprocess.run(command, check=True), PATIENCE_SECONDS)
    )
    disturbed = sum(person.connections > 1 for person in people)
    print(f"ok: {PEOPLE * MESSAGES_EACH} messages, none lost or doubled")
    print(f"{disturbed} of {PEOPLE} people had to reconnect; {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1].rstrip("/"), sys.argv[2:])
