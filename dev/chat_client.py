"""A chat client that reconnects, resends and catches up, as docs/architecture/protocol.md asks."""

import asyncio
import contextlib
import json
import uuid

import httpx
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

# IDs can become visible slightly out of order, so catching up starts a little earlier.
OVERLAP = 20
PAGE = 100


class ChatClient:
    def __init__(self, core_url: str, realtime_url: str, room_id: int = 1) -> None:
        self._http = httpx.AsyncClient(base_url=core_url, timeout=10)
        self._realtime_url = realtime_url.replace("http", "ws", 1)
        self._room_id = room_id
        self._pending: dict[str, dict] = {}
        self._socket: ClientConnection | None = None
        self._task: asyncio.Task | None = None
        self.username = ""
        self.token = ""
        self.received: dict[int, dict] = {}
        self.connections = 0
        self.close_codes: list[int | None] = []

    async def join(self) -> None:
        response = await self._http.post("/auth/join", json={})
        response.raise_for_status()
        self.username = response.json()["username"]
        self.token = response.json()["access_token"]

    def start(self) -> None:
        self._task = asyncio.create_task(self._stay_connected())

    async def stop(self) -> None:
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        await self._http.aclose()

    async def send(self, content: str) -> None:
        nonce = uuid.uuid4().hex
        self._pending[nonce] = {
            "event": "send_message",
            "room_id": self._room_id,
            "content": content,
            "nonce": nonce,
        }
        await self._try_send(self._pending[nonce])

    @property
    def has_unconfirmed(self) -> bool:
        return bool(self._pending)

    async def _try_send(self, message: dict) -> None:
        if self._socket is not None:
            # If this fails the connection is gone, and reconnecting sends it again.
            with contextlib.suppress(WebSocketException):
                await self._socket.send(json.dumps(message))

    async def _stay_connected(self) -> None:
        while True:
            with contextlib.suppress(OSError, WebSocketException, httpx.HTTPError):
                url = f"{self._realtime_url}/ws?token={self.token}"
                async with connect(url, proxy=None) as socket:
                    await self._serve(socket)
            self._socket = None
            await asyncio.sleep(0.2)

    async def _serve(self, socket: ClientConnection) -> None:
        self.connections += 1
        self._socket = socket
        try:
            await self._catch_up()
            for message in list(self._pending.values()):
                await self._try_send(message)
            async for text in socket:
                await self._handle(json.loads(text))
        finally:
            self.close_codes.append(socket.close_code)

    async def _handle(self, event: dict) -> None:
        if event["event"] == "new_message":
            self._accept(event["message"])
        elif event["event"] == "error" and event["retry"]:
            await asyncio.sleep(0.2)
            if event["nonce"] in self._pending:
                await self._try_send(self._pending[event["nonce"]])

    async def _catch_up(self) -> None:
        after = max(max(self.received, default=0) - OVERLAP, 0)
        while True:
            response = await self._http.get(
                f"/api/rooms/{self._room_id}/messages",
                params={"after": after, "limit": PAGE},
                headers={"Authorization": f"Bearer {self.token}"},
            )
            response.raise_for_status()
            messages = response.json()
            for message in messages:
                self._accept(message)
            if len(messages) < PAGE:
                return
            after = messages[-1]["id"]

    def _accept(self, message: dict) -> None:
        self.received[message["id"]] = message
        self._pending.pop(message["nonce"], None)
