import asyncio
from collections.abc import Awaitable, Callable, Iterable

import structlog

logger = structlog.get_logger(__name__)


class ThumbnailWorker:
    """Renders previews in the background, one at a time so chat stays responsive."""

    def __init__(self, render: Callable[[int], Awaitable[None]]) -> None:
        self._render = render
        self._queue: asyncio.Queue[int] = asyncio.Queue()

    def enqueue(self, attachment_ids: Iterable[int]) -> None:
        for attachment_id in attachment_ids:
            self._queue.put_nowait(attachment_id)

    async def run(self) -> None:
        while True:
            attachment_id = await self._queue.get()
            try:
                await self._render(attachment_id)
            except Exception:
                logger.exception("thumbnail_failed", attachment_id=attachment_id)
            finally:
                self._queue.task_done()
