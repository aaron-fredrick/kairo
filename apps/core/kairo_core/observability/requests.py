"""A span and a measurement for each HTTP request."""

import time

import structlog
from opentelemetry import metrics, propagate, trace
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = structlog.get_logger(__name__)

# Anyone can make up methods, and each would become a series of its own in the metrics.
_METHODS = {"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"}

_tracer = trace.get_tracer(__name__)
_duration = metrics.get_meter(__name__).create_histogram(
    "http.server.request.duration",
    unit="s",
    description="Duration of HTTP server requests.",
    explicit_bucket_boundaries_advisory=[
        0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10,
    ],
)  # fmt: skip


class RequestTelemetryMiddleware:
    """Continues the caller's trace, or starts one.

    Records the route's pattern instead of the address, which can contain names and searches.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith("/health/"):
            await self._app(scope, receive, send)
            return
        started = time.perf_counter()
        method = scope["method"] if scope["method"] in _METHODS else "_OTHER"
        with _tracer.start_as_current_span(
            method,
            context=propagate.extract(Headers(scope=scope)),
            kind=trace.SpanKind.SERVER,
        ) as span:
            status_code = await self._answer(scope, receive, send)
            route = getattr(scope.get("route"), "path", None)
            attributes = {
                "http.request.method": method,
                "http.response.status_code": status_code,
                "url.scheme": scope["scheme"],
            }
            if route:
                attributes["http.route"] = route
                span.update_name(f"{method} {route}")
            if status_code >= 500:
                attributes["error.type"] = str(status_code)
                span.set_status(trace.StatusCode.ERROR)
            span.set_attributes(attributes)
            _duration.record(time.perf_counter() - started, attributes)

    async def _answer(self, scope: Scope, receive: Receive, send: Send) -> int:
        status_code: int | None = None

        async def tracked_send(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self._app(scope, receive, tracked_send)
        except Exception:
            # Logged here, where the trace is known.
            logger.exception("request_failed")
            if status_code is not None:
                raise
            trace_id = trace.get_current_span().get_span_context().trace_id
            detail = (
                "Something went wrong on the server. If you report this, include the code "
                f"{trace.format_trace_id(trace_id)}"
            )
            await JSONResponse({"detail": detail}, status_code=500)(scope, receive, tracked_send)
        return status_code or 500
