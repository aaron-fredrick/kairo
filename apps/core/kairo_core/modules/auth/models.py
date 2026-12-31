from datetime import datetime
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from kairo_core.infra.database import Base, TimestampMixin, UtcDateTime


class AccountStatus(StrEnum):
    ACTIVE = "active"
    REMOVED = "removed"  # kicked; may join again
    BANNED = "banned"


# Stored as text rather than a database enum, so adding a value needs no schema change.
_STATUS_TYPE = Enum(
    AccountStatus,
    native_enum=False,
    create_constraint=False,
    length=20,
    values_callable=lambda statuses: [status.value for status in statuses],
)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Always lowercase, so nobody can pose as someone else with another spelling.
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    hashed_password: Mapped[str | None] = mapped_column(String(128))
    pfp_hash: Mapped[str | None] = mapped_column(String(64))
    is_anonymous: Mapped[bool] = mapped_column(default=False)
    # The owner: the one account that nobody else can act on.
    is_superadmin: Mapped[bool] = mapped_column(default=False)
    status: Mapped[AccountStatus] = mapped_column(
        _STATUS_TYPE, default=AccountStatus.ACTIVE, server_default=AccountStatus.ACTIVE.value
    )
    ban_reason: Mapped[str | None] = mapped_column(String(200))
    # Kept to within a quarter of an hour, because apps renew their session that often.
    last_seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime, index=True)


class Session(Base, TimestampMixin):
    """One signed-in device. Revoking it invalidates its access tokens immediately."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
