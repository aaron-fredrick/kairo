from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query, Response, UploadFile, status
from pydantic import BaseModel

from kairo_core.dependencies import (
    AuthServiceDep,
    CurrentUser,
    EventBusDep,
    MediaServiceDep,
    MessageServiceDep,
    SettingsDep,
)
from kairo_core.errors import TooLargeError
from kairo_core.infra.events import USERS_CHANNEL
from kairo_core.modules.media.urls import avatar_urls

data_router = APIRouter(prefix="/api/data", tags=["Media"])
avatar_router = APIRouter(prefix="/api/users", tags=["Users"])

# Stored files never change: a different file gets a different address.
_IMMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable"}

AvatarHash = Annotated[str, Query(alias="hash", pattern="^[0-9a-f]{16,64}$")]


class StagedFileResponse(BaseModel):
    upload_id: str
    original_filename: str
    mime_type: str
    size_bytes: int


class StagedAvatarResponse(BaseModel):
    pfp_upload_id: str
    filename: str


class ConfirmAvatarRequest(BaseModel):
    pfp_upload_id: str


class AvatarResponse(BaseModel):
    pfp_hash: str
    pfp_urls: dict[str, str]


async def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise TooLargeError(f"File is larger than {max_bytes // (1024 * 1024)} MB")
    return data


@data_router.post("/upload/file", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile, user: CurrentUser, media: MediaServiceDep, settings: SettingsDep
) -> StagedFileResponse:
    data = await _read_upload(file, settings.upload_max_bytes)
    staged = await media.stage_file(user, file.filename or "", data)
    return StagedFileResponse(
        upload_id=staged.id,
        original_filename=staged.filename,
        mime_type=staged.upload.mime_type,
        size_bytes=staged.upload.size_bytes,
    )


@data_router.post("/upload/pfp", status_code=status.HTTP_201_CREATED)
async def upload_avatar(
    file: UploadFile, user: CurrentUser, media: MediaServiceDep, settings: SettingsDep
) -> StagedAvatarResponse:
    data = await _read_upload(file, settings.upload_max_bytes)
    staged = await media.stage_avatar(user, file.filename or "", data)
    return StagedAvatarResponse(pfp_upload_id=staged.id, filename=staged.filename)


@avatar_router.post("/me/pfp")
async def confirm_avatar(
    request: ConfirmAvatarRequest,
    user: CurrentUser,
    media: MediaServiceDep,
    auth: AuthServiceDep,
    events: EventBusDep,
) -> AvatarResponse:
    avatar_hash = await media.create_avatar(user, request.pfp_upload_id)
    await auth.set_avatar(user, avatar_hash)
    response = AvatarResponse(pfp_hash=avatar_hash, pfp_urls=avatar_urls(avatar_hash))
    await events.publish(
        USERS_CHANNEL,
        {"event": "pfp_updated", "user_id": user.id, "pfp_urls": response.pfp_urls},
    )
    return response


@data_router.get("/download")
async def download(
    attachment_id: int, user: CurrentUser, media: MediaServiceDep, messages: MessageServiceDep
) -> Response:
    attachment = await messages.require_visible_attachment(user, attachment_id)
    return Response(
        content=await media.read_file(attachment),
        media_type=attachment.upload.mime_type,
        headers={
            # Always a download: an uploaded page must never run as part of Kairo.
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(attachment.filename)}",
            "X-Content-Type-Options": "nosniff",
            **_IMMUTABLE,
        },
    )


@data_router.get("/thumbnails")
async def get_thumbnail(
    attachment_id: int,
    user: CurrentUser,
    media: MediaServiceDep,
    messages: MessageServiceDep,
    size: str = "512",
) -> Response:
    attachment = await messages.require_visible_attachment(user, attachment_id)
    image = await media.read_thumbnail(attachment, size)
    return Response(content=image, media_type="image/webp", headers=_IMMUTABLE)


@data_router.get("/pfp")
async def get_avatar(
    avatar_hash: AvatarHash, _user: CurrentUser, media: MediaServiceDep, size: str = "512"
) -> Response:
    image = await media.read_avatar(avatar_hash, size)
    return Response(content=image, media_type="image/webp", headers=_IMMUTABLE)
