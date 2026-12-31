"""The separate worker: makes previews, so that core does not have to.

It reads and writes files, and tells core over HTTP. It has no access to the database.
"""

import asyncio
import contextlib
import signal

import httpx
import structlog
from botocore.exceptions import BotoCoreError, ClientError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from kairo_core.config import WorkerSettings
from kairo_core.infra.storage import FileStorage, open_storage
from kairo_core.infra.storage_identity import require_storage
from kairo_core.modules.media.preview_queue import PreviewJob, RedisPreviewQueue
from kairo_core.modules.media.previews import (
    PreviewSource,
    store_plain_tiles,
    store_previews,
    trace_previews,
)
from kairo_core.observability.logging import configure_logging
from kairo_core.observability.telemetry import flush_telemetry, start_telemetry, trace_headers

logger = structlog.get_logger(__name__)

_SERVICE_NAME = "kairo-worker"
_WAIT_SECONDS = 1
_PAUSE_SECONDS = 1
# A file that ends the worker this many times, for example by using up its memory, stays closed.
_MAX_ATTEMPTS = 3
_UNAVAILABLE = (RedisError, httpx.HTTPError, BotoCoreError, ClientError, OSError)


class Worker:
    def __init__(
        self, queue: RedisPreviewQueue, storage: FileStorage, core: httpx.AsyncClient
    ) -> None:
        self._queue = queue
        self._storage = storage
        self._core = core

    async def run(self, stop: asyncio.Event) -> None:
        """Work until told to stop, and finish the job in hand first."""
        is_storage_checked = False
        while not stop.is_set():
            try:
                if not is_storage_checked:
                    await self.check_storage()
                    is_storage_checked = True
                    logger.info("worker_started")
                await self.work_once(_WAIT_SECONDS)
            except _UNAVAILABLE as error:
                # The job stays in the queue, and is taken again after a while.
                logger.warning("worker_waiting", reason=type(error).__name__, detail=str(error))
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), _PAUSE_SECONDS)

    async def check_storage(self) -> None:
        """Raise if core keeps its files somewhere else."""
        response = await self._core.get("/internal/storage")
        await require_storage(self._storage, response.raise_for_status().json()["storage_id"])

    async def work_once(self, wait_seconds: float) -> bool:
        """Do one job; return False if there was none."""
        job = await self._queue.take(wait_seconds)
        if job is None:
            return False
        with trace_previews(job.trace):
            await self._make_previews(job)
        await self._queue.finish(job)
        return True

    async def _make_previews(self, job: PreviewJob) -> None:
        path = f"/internal/previews/{job.attachment_id}"
        response = await self._core.get(path, headers=trace_headers())
        if response.status_code == httpx.codes.NOT_FOUND:
            return  # the message was deleted meanwhile
        task = response.raise_for_status().json()
        source = PreviewSource(task["content_hash"], task["mime_type"], task["filename"])
        if not task["is_ready"]:
            # Before each file, because a NAS can disappear at any time.
            await self.check_storage()
            try:
                await self._render(source)
            except FileNotFoundError:
                logger.error("file_missing", attachment_id=job.attachment_id)
                return
        response = await self._core.post(f"{path}/ready", headers=trace_headers())
        if response.status_code != httpx.codes.NOT_FOUND:
            response.raise_for_status()
            logger.info("previews_made", attachment_id=job.attachment_id)

    async def _render(self, source: PreviewSource) -> None:
        attempts = await self._queue.start_attempt(source.content_hash)
        try:
            if attempts > _MAX_ATTEMPTS:
                logger.error("file_given_up", content_hash=source.content_hash)
                await store_plain_tiles(self._storage, source)
            else:
                await store_previews(self._storage, source)
        finally:
            # Not reached when the file ends the whole process: that is what is being counted.
            await self._queue.end_attempt(source.content_hash)


async def run_worker(settings: WorkerSettings) -> None:
    start_telemetry(_SERVICE_NAME)
    configure_logging(settings.log_level, settings.log_json, _SERVICE_NAME)
    stop = asyncio.Event()
    _stop_on_signal(stop)
    # The older protocol, because the newer one answers stream commands in another shape.
    redis = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True, protocol=2)
    core = httpx.AsyncClient(
        base_url=settings.core_url,
        headers={"X-Internal-Secret": settings.internal_secret.get_secret_value()},
        timeout=30,
    )
    async with redis, core:
        storage = await open_storage(settings)
        queue = RedisPreviewQueue(redis, settings.job_retry_seconds)
        await Worker(queue, storage, core).run(stop)
    logger.info("worker_stopped")
    await asyncio.to_thread(flush_telemetry)


def _stop_on_signal(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT", "SIGBREAK"):  # the last one exists on Windows only
        if number := getattr(signal, name, None):
            signal.signal(number, lambda *_: loop.call_soon_threadsafe(stop.set))
