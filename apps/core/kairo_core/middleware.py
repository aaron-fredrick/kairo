"""Checks that run before a request reaches a route."""

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_FORM_OVERHEAD_BYTES = 1024 * 1024


class IpFilterMiddleware:
    """Applies the IP allowlist and blocklist to HTTP and WebSocket connections."""

    def __init__(self, app: ASGIApp, allowed: frozenset[str], blocked: frozenset[str]) -> None:
        self._app = app
        self._allowed = allowed
        self._blocked = blocked

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or self._is_permitted(scope):
            await self._app(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            response = JSONResponse({"detail": "Access denied"}, status_code=403)
            await response(scope, receive, send)

    def _is_permitted(self, scope: Scope) -> bool:
        address = scope["client"][0] if scope.get("client") else None
        if address in self._blocked:
            return False
        return not self._allowed or address in self._allowed


class _BodyTooLargeError(Exception):
    pass


class BodyLimitMiddleware:
    """Rejects oversized uploads while they arrive, before they fill the disk."""

    def __init__(self, app: ASGIApp, max_upload_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_upload_bytes + _FORM_OVERHEAD_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self._max_bytes:
            await self._reject(scope, receive, send)
            return

        received = 0
        is_too_large = False
        has_started = False

        async def limited_receive() -> Message:
            nonlocal received, is_too_large
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                is_too_large = True
                raise _BodyTooLargeError
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal has_started
            # FastAPI answers any error while reading a body with a vague 400; replace that.
            if is_too_large and not has_started:
                return
            has_started = True
            await send(message)

        try:
            await self._app(scope, limited_receive, tracked_send)
        except _BodyTooLargeError:
            if has_started:
                raise
        if is_too_large and not has_started:
            await self._reject(scope, receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse({"detail": "Request is too large"}, status_code=413)
        await response(scope, receive, send)
