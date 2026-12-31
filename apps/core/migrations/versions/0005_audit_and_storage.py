"""Add the activity log, when people were last seen, and which file storage belongs to the server."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("target_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("detail", sa.String(200)),
        sa.Column("trace_id", sa.String(32)),
    )
    for name in ("created_at", "actor_id", "target_id"):
        op.create_index(f"ix_audit_entries_{name}", "audit_entries", [name])

    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True)))
    op.create_index("ix_users_last_seen_at", "users", ["last_seen_at"])
    op.execute(
        "UPDATE users SET last_seen_at = "
        "(SELECT MAX(updated_at) FROM sessions WHERE sessions.user_id = users.id)"
    )
    op.add_column("server_settings", sa.Column("storage_id", sa.String(32)))


def downgrade() -> None:
    op.drop_column("server_settings", "storage_id")
    op.drop_index("ix_users_last_seen_at", table_name="users")
    op.drop_column("users", "last_seen_at")
    op.drop_table("audit_entries")
