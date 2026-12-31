from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from kairo_core.infra.database import Base, TimestampMixin, UtcDateTime


class JoinPolicy(StrEnum):
    OPEN = "open"
    INVITE_ONLY = "invite_only"


class ServerSettings(Base, TimestampMixin):
    """What administrators can change while the server runs. There is exactly one row."""

    __tablename__ = "server_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    join_policy: Mapped[str] = mapped_column(String(20))
    allow_guests: Mapped[bool]
    # Which file storage belongs to this server.
    storage_id: Mapped[str | None] = mapped_column(String(32))


class Role(Base, TimestampMixin):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    color: Mapped[str | None] = mapped_column(String(7))
    # Higher outranks lower. The default role, which everyone has, is always 0.
    position: Mapped[int]
    is_default: Mapped[bool] = mapped_column(default=False)
    permissions: Mapped[list[str]] = mapped_column(JSON)


class MemberRole(Base):
    __tablename__ = "member_roles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Category(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    position: Mapped[int]


class Room(Base, TimestampMixin):
    """A channel. "Room" is its name in the API and the database."""

    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(200))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    position: Mapped[int] = mapped_column(default=0, server_default="0")
    # Visible only to administrators and the roles in `room_roles`.
    is_private: Mapped[bool] = mapped_column(default=False)


class RoomRole(Base):
    """A role that may see a private channel."""

    __tablename__ = "room_roles"

    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Invite(Base, TimestampMixin):
    __tablename__ = "invites"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    max_uses: Mapped[int | None]
    uses: Mapped[int] = mapped_column(default=0)
