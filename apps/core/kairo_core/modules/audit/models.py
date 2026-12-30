from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from kairo_core.infra.database import Base, UtcDateTime


class Action(StrEnum):
    JOINED = "joined"
    ACCOUNT_CREATED = "account_created"
    SIGNED_IN = "signed_in"
    SIGN_IN_FAILED = "sign_in_failed"
    SIGNED_OUT = "signed_out"
    PASSWORD_CHANGED = "password_changed"  # noqa: S105 - not a password
    PASSWORD_RESET = "password_reset"  # noqa: S105 - not a password
    MEMBER_KICKED = "member_kicked"
    MEMBER_BANNED = "member_banned"
    MEMBER_UNBANNED = "member_unbanned"
    MEMBER_ROLES_SET = "member_roles_set"
    ROLE_CREATED = "role_created"
    ROLE_UPDATED = "role_updated"
    ROLE_DELETED = "role_deleted"
    ROLES_ARRANGED = "roles_arranged"
    CHANNEL_CREATED = "channel_created"
    CHANNEL_UPDATED = "channel_updated"
    CHANNEL_DELETED = "channel_deleted"
    CATEGORY_CREATED = "category_created"
    CATEGORY_UPDATED = "category_updated"
    CATEGORY_DELETED = "category_deleted"
    INVITE_CREATED = "invite_created"
    INVITE_DELETED = "invite_deleted"
    MESSAGE_REMOVED = "message_removed"
    SETTINGS_CHANGED = "settings_changed"


class AuditEntry(Base):
    """Something a person did. Never contains messages, addresses or secrets."""

    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, server_default=func.now(), index=True)
    action: Mapped[str] = mapped_column(String(40))
    # Unknown for a failed sign-in: it need not have been the account's owner.
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # The person it was done to.
    target_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # A name that may be gone later, such as a deleted channel's.
    detail: Mapped[str | None] = mapped_column(String(200))
    # Finds the logs and the trace of the request.
    trace_id: Mapped[str | None] = mapped_column(String(32))
