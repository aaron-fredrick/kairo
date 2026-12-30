"""A round-robin TCP load balancer, standing in for a reverse proxy during tests.

python balancer.py <port> <target port>...
"""

import asyncio
import contextlib
import itertools
import sys


async def _open_target(targets: itertools.cycle, count: int):
    for _ in range(count):
        with contextlib.suppress(OSError):
            return await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", next(targets)), timeout=1
            )
    return None


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with contextlib.suppress(ConnectionError):
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    writer.close()


async def main(port: int, target_ports: list[int]) -> None:
    targets = itertools.cycle(target_ports)

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        target = await _open_target(targets, len(target_ports))
        if target is None:
            writer.close()
            return
        await asyncio.gather(_copy(reader, target[1]), _copy(target[0], writer))

    async with await asyncio.start_server(handle, "127.0.0.1", port) as server:
        await server.serve_forever()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main(int(sys.argv[1]), [int(port) for port in sys.argv[2:]]))
