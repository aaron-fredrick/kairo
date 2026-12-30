"""Makes previews, for core itself and for the separate worker."""

import asyncio
from dataclasses import dataclass

from kairo_core.infra.storage import FileStorage
from kairo_core.modules.media.images import render_thumbnails
from kairo_core.modules.media.keys import blob_key, thumbnail_key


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
