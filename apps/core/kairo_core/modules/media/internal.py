"""What the worker asks core. Present only when INTERNAL_SECRET is set."""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from kairo_core.dependencies import (
    ContainerDep,
    MediaServiceDep,
    MessageServiceDep,
    require_internal_secret,
)
from kairo_core.errors import NotFoundError
from kairo_core.modules.media.models import Attachment
from kairo_core.modules.media.service import MediaService

router = APIRouter(
    prefix="/internal",
    dependencies=[Depends(require_internal_secret)],
    include_in_schema=False,
)


class PreviewTask(BaseModel):
    content_hash: str
    mime_type: str
    filename: str
    is_ready: bool


class StorageResponse(BaseModel):
    storage_id: str


@router.get("/storage")
async def get_storage(container: ContainerDep) -> StorageResponse:
    return StorageResponse(storage_id=container.storage_id)


@router.get("/previews/{attachment_id}")
async def get_preview_task(attachment_id: int, media: MediaServiceDep) -> PreviewTask:
    attachment = await _require_attachment(media, attachment_id)
    return PreviewTask(
        content_hash=attachment.upload.hash_id,
        mime_type=attachment.upload.mime_type,
        filename=attachment.filename,
        is_ready=attachment.upload.thumbnails_ready,
    )


@router.post("/previews/{attachment_id}/ready", status_code=status.HTTP_204_NO_CONTENT)
async def report_previews_ready(
    attachment_id: int, media: MediaServiceDep, messages: MessageServiceDep
) -> None:
    attachment = await _require_attachment(media, attachment_id)
    await media.mark_previews_ready(attachment)
    await messages.announce_previews(attachment)


async def _require_attachment(media: MediaService, attachment_id: int) -> Attachment:
    attachment = await media.get_attachment(attachment_id)
    if attachment is None:
        raise NotFoundError("Attachment not found")
    return attachment
