import asyncio
import hashlib
import mimetypes
import secrets
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.errors import InvalidRequestError, NotFoundError
from kairo_core.infra.storage import FileStorage
from kairo_core.modules.auth.models import User
from kairo_core.modules.media.images import clean_image, render_avatar
from kairo_core.modules.media.keys import avatar_key, blob_key, thumbnail_key
from kairo_core.modules.media.models import Attachment, StagedUpload, Upload
from kairo_core.modules.media.previews import PreviewSource, store_previews
from kairo_core.modules.media.urls import IMAGE_SIZES

logger = structlog.get_logger(__name__)

_DEFAULT_MIME = "application/octet-stream"
_MAX_FILENAME_LENGTH = 255
_STAGED_LIFETIME = timedelta(hours=24)


@dataclass(frozen=True)
class Usage:
    files: int
    size_bytes: int


class MediaService:
    def __init__(self, db: AsyncSession, storage: FileStorage) -> None:
        self._db = db
        self._storage = storage

    async def stage_file(self, user: User, filename: str, data: bytes) -> StagedUpload:
        """Store a file for its uploader until they use it."""
        cleaned = await asyncio.to_thread(clean_image, data)
        if cleaned:
            data, mime_type = cleaned
        else:
            mime_type = _guess_mime(filename)

        # Stored before the row exists, so a row never points to a missing file.
        content_hash = hashlib.sha256(data).hexdigest()
        await self._storage.put(blob_key(content_hash), data)
        upload = await self._get_or_create_upload(content_hash, mime_type, len(data))

        staged = StagedUpload(
            id=secrets.token_hex(16),
            user_id=user.id,
            upload=upload,
            filename=_clean_filename(filename),
        )
        self._db.add(staged)
        await self._db.commit()
        return staged

    async def stage_avatar(self, user: User, filename: str, data: bytes) -> StagedUpload:
        if await asyncio.to_thread(clean_image, data) is None:
            raise InvalidRequestError("File must be a JPEG, PNG, WebP or GIF image")
        return await self.stage_file(user, filename, data)

    async def attach(
        self, user: User, message_id: int, staged_ids: Sequence[str]
    ) -> list[Attachment]:
        """Turn the user's staged files into attachments, within the caller's transaction."""
        attachments = []
        for staged_id in dict.fromkeys(staged_ids):
            staged = await self._require_staged(user, staged_id)
            attachments.append(
                Attachment(message_id=message_id, upload=staged.upload, filename=staged.filename)
            )
            await self._db.delete(staged)
        self._db.add_all(attachments)
        await self._db.flush()
        return attachments

    async def create_avatar(self, user: User, staged_id: str) -> str:
        """Render the staged image in every avatar size and return the avatar's hash."""
        staged = await self._require_staged(user, staged_id)
        data = await self._storage.get(blob_key(staged.upload.hash_id))
        try:
            variants = await asyncio.to_thread(render_avatar, data)
        except ValueError as error:
            raise InvalidRequestError("File must be a JPEG, PNG, WebP or GIF image") from error
        avatar_hash = staged.upload.hash_id[:32]
        for size, image in variants.items():
            await self._storage.put(avatar_key(avatar_hash, size), image)
        await self._db.delete(staged)
        await self._db.commit()
        return avatar_hash

    async def list_attachments(self, message_ids: Sequence[int]) -> dict[int, list[Attachment]]:
        grouped: dict[int, list[Attachment]] = defaultdict(list)
        if message_ids:
            query = (
                select(Attachment)
                .where(Attachment.message_id.in_(message_ids))
                .order_by(Attachment.id)
            )
            for attachment in await self._db.scalars(query):
                grouped[attachment.message_id].append(attachment)
        return grouped

    async def get_attachment(self, attachment_id: int) -> Attachment | None:
        """Look up an attachment. The caller must check that the user may see its message."""
        return await self._db.get(Attachment, attachment_id)

    async def read_file(self, attachment: Attachment) -> bytes:
        return await self._read(blob_key(attachment.upload.hash_id))

    async def read_thumbnail(self, attachment: Attachment, size: str) -> bytes:
        _require_size(size)
        if not attachment.upload.thumbnails_ready:
            raise NotFoundError("Preview is not ready")
        return await self._read(thumbnail_key(attachment.upload.hash_id, size))

    async def read_avatar(self, avatar_hash: str, size: str) -> bytes:
        _require_size(size)
        return await self._read(avatar_key(avatar_hash, size))

    async def ensure_previews(self, attachment: Attachment) -> None:
        upload = attachment.upload
        if upload.thumbnails_ready:
            return
        source = PreviewSource(upload.hash_id, upload.mime_type, attachment.filename)
        await store_previews(self._storage, source)
        await self.mark_previews_ready(attachment)

    async def mark_previews_ready(self, attachment: Attachment) -> None:
        attachment.upload.thumbnails_ready = True
        await self._db.commit()

    async def list_attachments_without_previews(self) -> list[int]:
        query = select(Attachment.id).join(Upload).where(Upload.thumbnails_ready.is_(False))
        return list(await self._db.scalars(query))

    async def count_attachments_without_previews(self) -> int:
        query = (
            select(func.count())
            .select_from(Attachment)
            .join(Upload)
            .where(Upload.thumbnails_ready.is_(False))
        )
        return await self._db.scalar(query) or 0

    async def get_usage(self) -> Usage:
        """Count the stored files, without their previews."""
        row = (
            await self._db.execute(
                select(func.count(), func.coalesce(func.sum(Upload.size_bytes), 0))
            )
        ).one()
        return Usage(files=row[0], size_bytes=row[1])

    async def delete_unused_files(self) -> None:
        """Delete files that were uploaded but never used."""
        cutoff = datetime.now(UTC) - _STAGED_LIFETIME
        await self._db.execute(delete(StagedUpload).where(StagedUpload.created_at < cutoff))
        deleted = await self._db.scalars(
            delete(Upload)
            .where(
                Upload.updated_at < cutoff,
                ~exists().where(Attachment.upload_id == Upload.id),
                ~exists().where(StagedUpload.upload_id == Upload.id),
            )
            .returning(Upload.hash_id)
            .execution_options(synchronize_session=False)
        )
        hashes = list(deleted)
        await self._db.commit()
        for content_hash in hashes:
            await self._storage.delete(blob_key(content_hash))
            for size in IMAGE_SIZES:
                await self._storage.delete(thumbnail_key(content_hash, size))
        if hashes:
            logger.info("unused_files_deleted", count=len(hashes))

    async def _get_or_create_upload(self, content_hash: str, mime_type: str, size: int) -> Upload:
        query = select(Upload).where(Upload.hash_id == content_hash)
        upload = await self._db.scalar(query)
        if upload is None:
            upload = Upload(hash_id=content_hash, mime_type=mime_type, size_bytes=size)
            try:
                async with self._db.begin_nested():
                    self._db.add(upload)
                return upload
            except IntegrityError:  # someone uploaded the same file at the same moment
                upload = (await self._db.scalars(query)).one()
        # Restarts the clock that `delete_unused_files` goes by.
        upload.updated_at = datetime.now(UTC)
        return upload

    async def _require_staged(self, user: User, staged_id: str) -> StagedUpload:
        staged = await self._db.get(StagedUpload, staged_id)
        if staged is None or staged.user_id != user.id:
            raise NotFoundError("Upload not found")
        return staged

    async def _read(self, key: str) -> bytes:
        try:
            return await self._storage.get(key)
        except FileNotFoundError as error:
            raise NotFoundError("File not found") from error


def _guess_mime(filename: str) -> str:
    mime_type = mimetypes.guess_type(filename)[0] or _DEFAULT_MIME
    # Clients show images inline, so only content that proved to be an image is called one.
    return _DEFAULT_MIME if mime_type.startswith("image/") else mime_type


def _clean_filename(filename: str) -> str:
    name = filename.replace("\\", "/").rpartition("/")[2]
    name = "".join(character for character in name if character.isprintable()).strip()
    return name[-_MAX_FILENAME_LENGTH:] or "file"


def _require_size(size: str) -> None:
    if size not in IMAGE_SIZES:
        raise InvalidRequestError(f"Size must be one of {', '.join(IMAGE_SIZES)}")
