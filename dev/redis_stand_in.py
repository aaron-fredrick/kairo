"""A small stand-in for Redis, for development on computers without one.

Publish and subscribe work here; every other command is answered by fakeredis.
Nothing is saved to disk. Never use it for a real server.

    python redis_stand_in.py <port>
"""

import asyncio
import contextlib
import sys

import fakeredis


class RedisStandIn:
    def __init__(self) -> None:
        self._data = fakeredis.FakeRedis()
        self._subscribers: dict[bytes, set[asyncio.StreamWriter]] = {}

    async def serve(self, port: int) -> None:
        async with await asyncio.start_server(self._handle_client, "127.0.0.1", port) as server:
            await server.serve_forever()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        channels: set[bytes] = set()
        queued: list[list[bytes]] | None = None
        try:
            while command := await _read_command(reader):
                name = command[0].upper()
                if name == b"MULTI":
                    queued = []
                    writer.write(b"+OK\r\n")
                elif name == b"EXEC":
                    answers = [self._execute(entry) for entry in queued or []]
                    writer.write(b"*%d\r\n" % len(answers) + b"".join(answers))
                    queued = None
                elif queued is not None:
                    queued.append(command)
                    writer.write(b"+QUEUED\r\n")
                elif name in (b"SUBSCRIBE", b"UNSUBSCRIBE"):
                    self._change_subscriptions(writer, channels, name, command[1:])
                elif name == b"PING" and channels:
                    writer.write(_encode([b"pong", b""]))
                else:
                    writer.write(self._execute(command))
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            for channel in channels:
                self._subscribers[channel].discard(writer)
            writer.close()

    def _change_subscriptions(
        self,
        writer: asyncio.StreamWriter,
        channels: set[bytes],
        name: bytes,
        requested: list[bytes],
    ) -> None:
        for channel in requested or list(channels):
            listeners = self._subscribers.setdefault(channel, set())
            if name == b"SUBSCRIBE":
                listeners.add(writer)
                channels.add(channel)
            else:
                listeners.discard(writer)
                channels.discard(channel)
            writer.write(_encode([name.lower(), channel, len(channels)]))

    def _execute(self, command: list[bytes]) -> bytes:
        name = command[0].upper()
        if name == b"HELLO":  # makes clients fall back to the older protocol spoken here
            return b"-ERR unknown command 'HELLO'\r\n"
        if name in (b"CLIENT", b"SELECT"):
            return b"+OK\r\n"
        if name == b"PING":
            return b"+PONG\r\n"
        if name == b"PUBLISH":
            listeners = list(self._subscribers.get(command[1], ()))
            for listener in listeners:
                listener.write(_encode([b"message", command[1], command[2]]))
            return _encode(len(listeners))
        try:
            return _encode(self._data.execute_command(*command))
        except Exception as error:  # whatever went wrong is the client's to handle
            return b"-ERR %s\r\n" % str(error).encode()


async def _read_command(reader: asyncio.StreamReader) -> list[bytes]:
    header = await reader.readline()
    if not header:
        return []
    parts = []
    for _ in range(int(header[1:])):
        length = int((await reader.readline())[1:])
        parts.append((await reader.readexactly(length + 2))[:-2])
    return parts


def _encode(value: object) -> bytes:
    if value is None:
        return b"$-1\r\n"
    if value is True:
        return b"+OK\r\n"
    if isinstance(value, int):
        return b":%d\r\n" % value
    if isinstance(value, (list, tuple)):
        return b"*%d\r\n" % len(value) + b"".join(map(_encode, value))
    data = value if isinstance(value, bytes) else str(value).encode()
    return b"$%d\r\n%s\r\n" % (len(data), data)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(RedisStandIn().serve(int(sys.argv[1])))
