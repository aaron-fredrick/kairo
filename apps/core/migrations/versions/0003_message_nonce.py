"""Remember each message's nonce, so it can safely be sent again."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("nonce", sa.String(64)))
    op.create_index(
        "uq_messages_sender_id_nonce", "messages", ["sender_id", "nonce"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_messages_sender_id_nonce", table_name="messages")
    op.drop_column("messages", "nonce")
