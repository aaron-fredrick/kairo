"""Links to media, as they appear in API responses and events."""

from typing import overload

IMAGE_SIZES = {"128": 128, "512": 512, "1024": 1024}


@overload
def avatar_urls(avatar_hash: str) -> dict[str, str]: ...
@overload
def avatar_urls(avatar_hash: None) -> None: ...
@overload
def avatar_urls(avatar_hash: str | None) -> dict[str, str] | None: ...
def avatar_urls(avatar_hash: str | None) -> dict[str, str] | None:
    if avatar_hash is None:
        return None
    return {size: f"/api/data/pfp?hash={avatar_hash}&size={size}" for size in IMAGE_SIZES}


def thumbnail_urls(attachment_id: int) -> dict[str, str]:
    # Addressed by attachment, not by content hash, so access follows the attachment's room.
    return {
        size: f"/api/data/thumbnails?attachment_id={attachment_id}&size={size}"
        for size in IMAGE_SIZES
    }


def download_url(attachment_id: int) -> str:
    return f"/api/data/download?attachment_id={attachment_id}"
