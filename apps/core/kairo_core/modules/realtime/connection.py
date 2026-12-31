"""One live WebSocket connection, carrying every channel its user may see."""

import asyncio
import contextlib
import json
import time
import uuid

import structlog
from fastapi import WebSocket, WebSocketDisconnect, status
from opentelemetry import metrics, trace

from kairo_core.container import Container
from kairo_core.errors import KairoError, UnauthorizedError
from kairo_core.infra.events import USERS_CHANNEL, Event, Unsubscribe, room_channel
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.schemas import UserSummary
from kairo_core.modules.message.schemas import parse_outgoing

logger = structlog.get_logger(__name__)

_tracer = trace.get_tracer(__name__)
# The gateway counts its own under the same name.
_connections = metrics.get_meter(__name__).create_up_down_counter(
    "kairo.connections.active", unit="{connection}", description="Open live connections."
)

_MAX_QUEUED_EVENTS = 200
_TYPING_INTERVAL_SECONDS = 2


class _AccessRevokedError(Exception):
    """The user's session ended."""


class _TooSlowError(Exception):
    """The client is not reading events fast enough."""


class LiveConnection:
    def __init__(
        self, websocket: WebSocket, container: Container, user: User, session_id: str
    ) -> None:
        self._websocket = websocket
        self._container = container
        self._user = user
        self._session_id = session_id
        self._id = uuid.uuid4().hex
        self._rooms: dict[int, Unsubscribe] = {}
        self._outbox: asyncio.Queue[Event] = asyncio.Queue(_MAX_QUEUED_EVENTS)
        self._overflowed = asyncio.Event()
        self._server_changed = asyncio.Event()
        self._last_typing = 0.0

    async def run(self, room_ids: set[int]) -> None:
        """Serve the connection until either side ends it."""
        presence = self._container.presence
        leave_users = None
        _connections.add(1)
        try:
            leave_users = await self._container.events.subscribe(USERS_CHANNEL, self._on_user_event)
            await self._follow_rooms(room_ids)
            await presence.renew(self._user.id, self._id)
            await self._websocket.accept()
            await self._announce(is_online=True)
            await self._serve()
        finally:
            _connections.add(-1)
            if leave_users:
                await leave_users()
            await self._follow_rooms(set())
            if await presence.leave(self._user.id, self._id):
                await self._announce(is_online=False)

    async def _serve(self) -> None:
        tasks = [
            asyncio.create_task(step())
            for step in (self._receive, self._send, self._check_access, self._watch_overflow)
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            # Not gather: when this connection is itself cancelled, gather would hide by whom.
            await asyncio.wait(tasks)
        await self._close([task.exception() for task in tasks if not task.cancelled()])

    async def _close(self, errors: list[BaseException | None]) -> None:
        if any(isinstance(error, WebSocketDisconnect) for error in errors):
            return
        code = status.WS_1011_INTERNAL_ERROR
        if any(isinstance(error, _AccessRevokedError) for error in errors):
            code = status.WS_1008_POLICY_VIOLATION
        elif any(isinstance(error, _TooSlowError) for error in errors):
            code = status.WS_1013_TRY_AGAIN_LATER
        else:
            for error in filter(None, errors):
                logger.error("connection_failed", exc_info=error)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await self._websocket.close(code)

    # -- From the client -------------------------------------------------------------------------

    async def _receive(self) -> None:
        while True:
            message = await self._websocket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message["code"])
            # Binary messages have no text, and get the same answer as any other bad input.
            await self._handle(message.get("text") or "")

    async def _handle(self, text: str) -> None:
        try:
            body = json.loads(text)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            await self._refuse("Expected a JSON object", None)
            return
        match body.get("event"):
            case "ping":
                await self._enqueue({"event": "pong"})
            case "typing":
                await self._announce_typing(body.get("room_id"))
            case "send_message":
                # Each message is a trace of its own; the connection stays open for hours.
                with _tracer.start_as_current_span("send_message", kind=trace.SpanKind.SERVER):
                    await self._send_message(body)
            case _:
                await self._refuse("Unknown event", body.get("nonce"))

    async def _send_message(self, body: dict) -> None:
        room_id = body.get("room_id")
        try:
            if type(room_id) is not int:
                await self._refuse("room_id must be a number", body.get("nonce"))
                return
            outgoing = parse_outgoing(body)
            async with self._container.open_services() as services:
                user = await services.auth.require_session(self._session_id, self._user.id)
                sent = await services.messages.send_room_message(user, room_id, outgoing)
        except UnauthorizedError as error:
            raise _AccessRevokedError from error
        except KairoError as error:
            await self._refuse(str(error), body.get("nonce"))
            return
        if not sent.is_new:
            await self._enqueue(sent.message.to_event())

    async def _announce_typing(self, room_id: object) -> None:
        now = time.monotonic()
        if type(room_id) is not int or room_id not in self._rooms:
            return
        if now - self._last_typing < _TYPING_INTERVAL_SECONDS:
            return
        self._last_typing = now
        await self._container.events.publish(
            room_channel(room_id),
            {"event": "typing", "room_id": room_id, "user_id": self._user.id},
        )

    async def _refuse(self, detail: str, nonce: object) -> None:
        await self._enqueue({"event": "error", "detail": detail, "nonce": nonce, "retry": False})

    # -- To the client ---------------------------------------------------------------------------

    async def _on_user_event(self, event: Event) -> None:
        if event["event"] != "server_changed":
            await self._enqueue(event)
        elif event["user_id"] in (None, self._user.id):
            # Passed on after access is checked, so the app then finds new channels connected.
            self._server_changed.set()

    async def _enqueue(self, event: Event) -> None:
        try:
            self._outbox.put_nowait(event)
        except asyncio.QueueFull:
            self._overflowed.set()

    async def _send(self) -> None:
        while True:
            await self._websocket.send_json(await self._outbox.get())

    async def _watch_overflow(self) -> None:
        # Dropping one event would leave a silent gap; after reconnecting the client catches up.
        await self._overflowed.wait()
        raise _TooSlowError

    # -- Access and presence ---------------------------------------------------------------------

    async def _check_access(self) -> None:
        """Check again regularly, and at once when something changed on the server."""
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._server_changed.wait(), self._container.settings.access_recheck_seconds
                )
            has_changed = self._server_changed.is_set()
            self._server_changed.clear()
            try:
                async with self._container.open_services() as services:
                    user = await services.auth.require_session(self._session_id, self._user.id)
                    rooms = await services.guild.list_visible_rooms(user)
            except KairoError as error:
                raise _AccessRevokedError from error
            await self._follow_rooms({room.id for room in rooms})
            self._user = user
            await self._container.presence.renew(self._user.id, self._id)
            if has_changed:
                await self._enqueue({"event": "server_changed"})

    async def _follow_rooms(self, room_ids: set[int]) -> None:
        for room_id in self._rooms.keys() - room_ids:
            await self._rooms.pop(room_id)()
        for room_id in room_ids - self._rooms.keys():
            self._rooms[room_id] = await self._container.events.subscribe(
                room_channel(room_id), self._enqueue
            )

    async def _announce(self, *, is_online: bool) -> None:
        await self._container.events.publish(
            USERS_CHANNEL,
            {
                "event": "presence_update",
                "user": UserSummary.build(self._user).model_dump(),
                "is_online": is_online,
            },
        )
