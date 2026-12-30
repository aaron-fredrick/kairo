import time

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REQUESTS = Counter("kairo_http_requests_total", "HTTP requests", ["method", "route", "status"])
_DURATION = Histogram("kairo_http_request_seconds", "HTTP request duration", ["method", "route"])


class MetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        started = time.perf_counter()
        status_code = 500

        async def tracked_send(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self._app(scope, receive, tracked_send)
        finally:
            # The route's pattern, not the real path: every id would become its own series.
            route = getattr(scope.get("route"), "path", "unmatched")
            _REQUESTS.labels(scope["method"], route, status_code).inc()
            _DURATION.labels(scope["method"], route).observe(time.perf_counter() - started)


def add_metrics(app: FastAPI) -> None:
    app.add_middleware(MetricsMiddleware)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
