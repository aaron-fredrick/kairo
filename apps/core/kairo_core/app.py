"""Assembles the core application."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from kairo_core import health, server_info
from kairo_core.config import Settings
from kairo_core.container import Container
from kairo_core.errors import KairoError
from kairo_core.middleware import BodyLimitMiddleware, IpFilterMiddleware
from kairo_core.modules.auth import router as auth
from kairo_core.modules.guild import router as guild
from kairo_core.modules.media import internal as media_internal
from kairo_core.modules.media import router as media
from kairo_core.modules.message import router as message
from kairo_core.modules.realtime import internal as realtime_internal
from kairo_core.modules.realtime import router as realtime
from kairo_core.observability.logging import configure_logging
from kairo_core.observability.metrics import add_metrics
from kairo_core.observability.tracing import add_tracing

logger = structlog.get_logger(__name__)

_MAINTENANCE_INTERVAL_SECONDS = 3600


def create_app(settings: Settings | None = None) -> FastAPI:
    # The checker cannot know that missing values are read from the environment.
    settings = settings or Settings()  # pyright: ignore[reportCallIssue]
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = await Container.open(settings)
        tasks: list[asyncio.Task[None]] = []
        try:
            await _prepare(container)
            app.state.container = container
            tasks = [asyncio.create_task(_maintain_regularly(container))]
            if container.local_previews:
                tasks.append(asyncio.create_task(container.local_previews.run()))
            logger.info("core_started", mode=settings.kairo_mode.value)
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await container.close()

    app = FastAPI(title="Kairo core", version="0.1.0", lifespan=lifespan)
    app.add_exception_handler(KairoError, _handle_kairo_error)
    _add_middleware(app, settings)
    _add_routes(app, settings)
    if settings.metrics_enabled:
        add_metrics(app)
    if settings.otel_enabled:
        add_tracing(app)
    if settings.web_dir:
        _serve_web_app(app, settings.web_dir)
    return app


async def _prepare(container: Container) -> None:
    async with container.open_services() as services:
        await services.auth.ensure_superadmin()
        await services.guild.prepare_new_server()


async def _maintain_regularly(container: Container) -> None:
    while True:
        try:
            async with container.open_services() as services:
                # Previews that were lost when core, a worker or Redis stopped.
                missing = await services.media.list_attachments_without_previews()
                await container.previews.enqueue(missing)
                await services.auth.delete_expired_sessions()
                await services.media.delete_unused_files()
        except Exception:
            logger.exception("maintenance_failed")
        await asyncio.sleep(_MAINTENANCE_INTERVAL_SECONDS)


def _add_middleware(app: FastAPI, settings: Settings) -> None:
    # The last one added runs first.
    app.add_middleware(BodyLimitMiddleware, max_upload_bytes=settings.upload_max_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        IpFilterMiddleware, allowed=settings.allowed_ips, blocked=settings.blocked_ips
    )


def _add_routes(app: FastAPI, settings: Settings) -> None:
    for router in (
        health.router,
        server_info.router,
        auth.auth_router,
        auth.users_router,
        guild.router,
        message.room_messages_router,
        message.rooms_router,
        message.search_router,
        message.direct_messages_router,
        media.data_router,
        media.avatar_router,
        realtime.router,
    ):
        app.include_router(router)
    if settings.internal_secret:
        app.include_router(realtime_internal.router)
        app.include_router(media_internal.router)


def _serve_web_app(app: FastAPI, web_dir: Path) -> None:
    if not (web_dir / "index.html").is_file():
        raise RuntimeError(f"WEB_DIR has no index.html: {web_dir}")
    # Mounted last, because it answers every path the routes above do not.
    app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")


async def _handle_kairo_error(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, KairoError):
        raise error
    headers = {"WWW-Authenticate": "Bearer"} if error.status_code == 401 else None
    return JSONResponse({"detail": str(error)}, status_code=error.status_code, headers=headers)
