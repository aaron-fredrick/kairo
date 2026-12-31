"""The schema from before migrations existed.

Databases created by those versions are marked as being at this revision.
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        )
        for name in ("created_at", "updated_at")
    ]


def _foreign_key(name: str, target: str = "users.id") -> sa.Column:
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(target, ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(50), nullable=False),
        sa.Column("hashed_password", sa.String(128)),
        sa.Column("pfp_hash", sa.String(64)),
        sa.Column("is_anonymous", sa.Boolean(), nullable=False),
        sa.Column("is_superadmin", sa.Boolean(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("description", sa.String(200)),
        *_timestamps(),
    )
    op.create_index("ix_rooms_name", "rooms", ["name"], unique=True)

    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("content", sa.Text(), nullable=False),
        _foreign_key("sender_id"),
        _foreign_key("room_id", "rooms.id"),
        *_timestamps(),
    )

    op.create_table(
        "direct_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("content", sa.Text(), nullable=False),
        _foreign_key("sender_id"),
        _foreign_key("recipient_id"),
        *_timestamps(),
    )
    op.create_index("ix_direct_messages_sender_id", "direct_messages", ["sender_id"])
    op.create_index("ix_direct_messages_recipient_id", "direct_messages", ["recipient_id"])
    op.create_index("ix_dm_conversation", "direct_messages", ["sender_id", "recipient_id"])

    op.create_table(
        "uploads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("extension", sa.String(20), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("hash_id", sa.String(64), nullable=False),
        sa.Column("storage_backend", sa.String(20), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("thumbnails_ready", sa.Boolean(), nullable=False),
        sa.Column("thumbnail_sha256_sm", sa.String(64)),
        sa.Column("thumbnail_sha256_md", sa.String(64)),
        sa.Column("thumbnail_sha256_lg", sa.String(64)),
        *_timestamps(),
    )
    op.create_index("ix_uploads_hash_id", "uploads", ["hash_id"], unique=True)

    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _foreign_key("message_id", "messages.id"),
        _foreign_key("upload_id", "uploads.id"),
        sa.Column("filename", sa.String(255), nullable=False),
        *_timestamps(),
    )


def downgrade() -> None:
    for table in ("attachments", "uploads", "direct_messages", "messages", "rooms", "users"):
        op.drop_table(table)
