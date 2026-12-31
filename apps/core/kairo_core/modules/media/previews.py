"""Makes previews, for core itself and for the separate worker."""

import asyncio
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from opentelemetry import metrics, trace
from opentelemetry.context import Context

from kairo_core.infra.storage import FileStorage
from kairo_core.modules.media.images import render_thumbnails
from kairo_core.modules.media.keys import blob_key, thumbnail_key

_tracer = trace.get_tracer(__name__)
_duration = metrics.get_meter(__name__).create_histogram(
    "kairo.previews.duration", unit="s", description="Time to make the previews of one file."
)


@contextmanager
def trace_previews(parent: Context) -> Iterator[None]:
    """Measure making one file's previews, as part of the trace of the message it came with."""
    started = time.perf_counter()
    attributes: dict[str, str] = {}
    try:
        with _tracer.start_as_current_span(
            "make previews", context=parent, kind=trace.SpanKind.CONSUMER
        ):
            yield
    except Exception as error:
        attributes["error.type"] = type(error).__name__
        raise
    finally:
        _duration.record(time.perf_counter() - started, attributes)


@dataclass(frozen=True)
class PreviewSource:
    content_hash: str
    mime_type: str
    filename: str


async def store_previews(storage: FileStorage, source: PreviewSource) -> None:
    data = await storage.get(blob_key(source.content_hash))
    await _render_and_store(storage, source, data, source.mime_type)


async def store_plain_tiles(storage: FileStorage, source: PreviewSource) -> None:
    """Store tiles with the file's type, without opening the file."""
    await _render_and_store(storage, source, b"", "")


async def _render_and_store(
    storage: FileStorage, source: PreviewSource, data: bytes, mime_type: str
) -> None:
    thumbnails = await asyncio.to_thread(render_thumbnails, data, mime_type, source.filename)
    for size, image in thumbnails.items():
        await storage.put(thumbnail_key(source.content_hash, size), image)
