"""Measure how quickly messages arrive with many people connected.

    uv run --project apps/core python dev/load.py --people 300 --rate 10

Everything runs on this computer, including the simulated people, so the numbers are
lower than what the services could do alone. Compare them between changes.
"""

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from websockets.asyncio.client import ClientConnection, connect

from stack import Service, Stack

ROOM = 1
JOINING_AT_ONCE = 20


async def measure(stack: Stack, people: int, rate: float, seconds: float) -> None:
    sockets = await _connect_all(stack, people)
    print(f"{people} people connected; memory: {_describe_memory(stack.gateways)}")

    sent_at: dict[str, float] = {}
    delays: list[float] = []
    readers = [asyncio.create_task(_read(socket, sent_at, delays)) for socket in sockets]
    count = int(rate * seconds)
    started = time.perf_counter()
    for number in range(count):
        await asyncio.sleep(max(0, started + number / rate - time.perf_counter()))
        nonce = uuid.uuid4().hex
        sent_at[nonce] = time.perf_counter()
        message = {"event": "send_message", "room_id": ROOM, "nonce": nonce}
        message["content"] = f"message {number}"
        await sockets[number % people].send(json.dumps(message))

    expected = count * people
    deadline = time.perf_counter() + 15
    while len(delays) < expected and time.perf_counter() < deadline:
        await asyncio.sleep(0.05)
    for reader in readers:
        reader.cancel()
    await asyncio.gather(*readers, return_exceptions=True)
    await asyncio.gather(*(socket.close() for socket in sockets))

    print(f"sent {count} messages in {seconds:g} s; {len(delays)} of {expected} deliveries arrived")
    if delays:
        middle, slowest = statistics.median(delays), statistics.quantiles(delays, n=100)[98]
        print(f"delay: median {middle * 1000:.0f} ms, 99% within {slowest * 1000:.0f} ms")
    if len(delays) != expected:
        sys.exit(1)


async def _connect_all(stack: Stack, people: int) -> list[ClientConnection]:
    turns = asyncio.Semaphore(JOINING_AT_ONCE)
    url = stack.gateway_url.replace("http", "ws", 1)
    async with httpx.AsyncClient(base_url=stack.core_url, timeout=30) as http:

        async def join() -> ClientConnection:
            async with turns:
                response = await http.post("/auth/join", json={})
                token = response.raise_for_status().json()["access_token"]
                return await connect(f"{url}/ws?token={token}", proxy=None)

        return await asyncio.gather(*(join() for _ in range(people)))


async def _read(socket: ClientConnection, sent_at: dict[str, float], delays: list[float]) -> None:
    async for text in socket:
        now = time.perf_counter()
        event = json.loads(text)
        if event["event"] == "new_message":
            delays.append(now - sent_at[event["message"]["nonce"]])


def _describe_memory(services: list[Service]) -> str:
    return ", ".join(f"{service.name} {_memory_mb(service.pid):.0f} MB" for service in services)


def _memory_mb(pid: int) -> float:
    if sys.platform == "win32":
        command = ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]
        memory = subprocess.check_output(command, text=True).split('","')[-1]
    else:
        memory = subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)], text=True)
    return int("".join(filter(str.isdigit, memory))) / 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--people", type=int, default=300)
    parser.add_argument("--rate", type=float, default=10, help="messages per second, all together")
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--gateways", type=int, default=2)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        with Stack(
            Path(folder),
            gateways=options.gateways,
            redis_url=os.environ.get("KAIRO_TEST_REDIS_URL"),
        ) as stack:
            asyncio.run(measure(stack, options.people, options.rate, options.seconds))


if __name__ == "__main__":
    main()
