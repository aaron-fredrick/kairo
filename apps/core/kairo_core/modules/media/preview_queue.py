"""Files waiting for a preview: in memory, or in Redis for separate workers."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

import structlog
from opentelemetry.context import Context
from opentelemetry.propagate import extract
from redis.asyncio import Redis
from redis.exceptions import RedisError, ResponseError

from kairo_core.modules.media.previews import trace_previews
from kairo_core.observability.telemetry import trace_headers

logger = structlog.get_logger(__name__)

_STREAM = "jobs:previews"
_GROUP = "workers"
_MAX_WAITING = 100_000
_ATTEMPTS_LIFETIME_SECONDS = 24 * 3600


class PreviewQueue(Protocol):
    async def enqueue(self, attachment_ids: Iterable[int]) -> None: ...


class LocalPreviewQueue:
    """Renders previews inside core, one at a time so chat stays responsive."""

    def __init__(self, render: Callable[[int], Awaitable[None]]) -> None:
        self._render = render
        # With the trace that each file belongs to.
        self._queue: asyncio.Queue[tuple[int, dict[str, str]]] = asyncio.Queue()

    async def enqueue(self, attachment_ids: Iterable[int]) -> None:
        for attachment_id in attachment_ids:
            self._queue.put_nowait((attachment_id, trace_headers()))

    async def run(self) -> None:
        while True:
            attachment_id, trace = await self._queue.get()
            try:
                with trace_previews(extract(trace)):
                    await self._render(attachment_id)
            except Exception:
                logger.exception("thumbnail_failed", attachment_id=attachment_id)
            finally:
                self._queue.task_done()


@dataclass(frozen=True)
class PreviewJob:
    entry_id: str
    attachment_id: int
    trace: Context


class RedisPreviewQueue:
    """Hands each job to one worker, and to another if that one does not finish it.

    Losing a job is harmless: core regularly queues every file that still has no preview.
    """

    def __init__(self, redis: Redis, retry_seconds: float = 60) -> None:
        self._redis = redis
        self._retry_milliseconds = int(retry_seconds * 1000)
        self._worker_name = uuid.uuid4().hex

    async def enqueue(self, attachment_ids: Iterable[int]) -> None:
        try:
            for attachment_id in attachment_ids:
                await self._redis.xadd(
                    _STREAM,
                    {"attachment_id": attachment_id, **trace_headers()},
                    maxlen=_MAX_WAITING,
                )
        except RedisError:
            # The message is already saved, so failing the request would mislead the sender.
            logger.exception("preview_enqueue_failed")

    async def take(self, wait_seconds: float) -> PreviewJob | None:
        """Return a job, or None if there was none for a while."""
        try:
            return await self._take_abandoned() or await self._take_new(wait_seconds)
        except ResponseError as error:
            if "NOGROUP" not in str(error):
                raise
            await self._create_group()
            return None

    async def finish(self, job: PreviewJob) -> None:
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.xack(_STREAM, _GROUP, job.entry_id)
            pipeline.xdel(_STREAM, job.entry_id)
            await pipeline.execute()

    async def start_attempt(self, content_hash: str) -> int:
        """Count an attempt to open this file, and return how many did not end yet."""
        key = _attempts_key(content_hash)
        attempts = await self._redis.incr(key)
        await self._redis.expire(key, _ATTEMPTS_LIFETIME_SECONDS)
        return attempts

    async def end_attempt(self, content_hash: str) -> None:
        await self._redis.delete(_attempts_key(content_hash))

    async def _take_abandoned(self) -> PreviewJob | None:
        answer = await self._redis.xautoclaim(
            _STREAM, _GROUP, self._worker_name, self._retry_milliseconds, count=1
        )
        return _first_job(answer[1])

    async def _take_new(self, wait_seconds: float) -> PreviewJob | None:
        # Its type covers every protocol; the worker's connection answers with nested lists.
        answer: Any = await self._redis.xreadgroup(
            _GROUP, self._worker_name, {_STREAM: ">"}, count=1, block=int(wait_seconds * 1000)
        )
        return _first_job(answer[0][1]) if answer else None

    async def _create_group(self) -> None:
        try:
            await self._redis.xgroup_create(_STREAM, _GROUP, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):  # another worker was faster
                raise


def _first_job(entries: list) -> PreviewJob | None:
    for entry_id, fields in entries:
        if fields:
            return PreviewJob(entry_id, int(fields["attachment_id"]), extract(fields))
    return None


def _attempts_key(content_hash: str) -> str:
    return f"previews:attempts:{content_hash}"
