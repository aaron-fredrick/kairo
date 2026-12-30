"""Add sessions, room access and staged uploads."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_UNUSED_UPLOAD_COLUMNS = (
    "original_filename",
    "extension",
    "storage_backend",
    "storage_path",
    "file_sha256",
    "thumbnail_sha256_sm",
    "thumbnail_sha256_md",
    "thumbnail_sha256_lg",
)
# Early versions indexed every primary key a second time.
_REDUNDANT_INDEXES = ("users", "rooms", "messages", "direct_messages", "uploads", "attachments")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        )
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("refresh_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("refresh_hash", name="uq_sessions_refresh_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])

    op.add_column(
        "rooms", sa.Column("required_role", sa.String(20), server_default="normal", nullable=False)
    )
    # Until now these two rooms were recognised by name.
    op.execute("UPDATE rooms SET required_role = 'admin' WHERE name = 'admins'")
    op.execute("UPDATE rooms SET required_role = 'moderator' WHERE name = 'moderators'")

    op.create_table(
        "staged_uploads",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("upload_id", sa.Integer(), sa.ForeignKey("uploads.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_staged_uploads_user_id", "staged_uploads", ["user_id"])
    op.create_index("ix_staged_uploads_upload_id", "staged_uploads", ["upload_id"])

    op.create_index("ix_messages_room_id_id", "messages", ["room_id", "id"])
    op.create_index("ix_attachments_message_id", "attachments", ["message_id"])
    op.create_index("ix_attachments_upload_id", "attachments", ["upload_id"])

    for table in _REDUNDANT_INDEXES:
        op.drop_index(f"ix_{table}_id", table_name=table, if_exists=True)
    for column in _UNUSED_UPLOAD_COLUMNS:
        op.drop_column("uploads", column)


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: this revision removed columns")
