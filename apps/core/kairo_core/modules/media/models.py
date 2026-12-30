from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from kairo_core.infra.database import Base, TimestampMixin


class Upload(Base, TimestampMixin):
    """One stored file. Identical files share a row, found by content hash."""

    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    hash_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    thumbnails_ready: Mapped[bool] = mapped_column(default=False)


class StagedUpload(Base, TimestampMixin):
    """A file someone uploaded but has not used in a message or as an avatar yet."""

    __tablename__ = "staged_uploads"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))

    upload: Mapped[Upload] = relationship(lazy="joined", innerjoin=True)


class Attachment(Base, TimestampMixin):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))

    upload: Mapped[Upload] = relationship(lazy="joined", innerjoin=True)
