"""Add roles, categories, invites, reactions and read states."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

_EVERYONE = ["add_reactions", "attach_files", "send_messages"]
_MODERATOR = ["create_invites", "kick_members", "manage_channels", "manage_messages"]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        )
        for name in ("created_at", "updated_at")
    ]


def _reference(name: str, target: str, **options) -> sa.Column:
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(target, ondelete="CASCADE"), nullable=False, **options
    )


def upgrade() -> None:
    op.create_table(
        "server_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("join_policy", sa.String(20), nullable=False),
        sa.Column("allow_guests", sa.Boolean(), nullable=False),
        *_timestamps(),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("color", sa.String(7)),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("permissions", sa.JSON(), nullable=False),
        *_timestamps(),
    )
    op.create_table(
        "member_roles",
        _reference("user_id", "users.id", primary_key=True),
        _reference("role_id", "roles.id", primary_key=True, index=True),
    )
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *_timestamps(),
    )
    op.create_table(
        "room_roles",
        _reference("room_id", "rooms.id", primary_key=True),
        _reference("role_id", "roles.id", primary_key=True, index=True),
    )
    op.create_table(
        "invites",
        sa.Column("code", sa.String(16), primary_key=True),
        _reference("created_by", "users.id"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("max_uses", sa.Integer()),
        sa.Column("uses", sa.Integer(), nullable=False),
        *_timestamps(),
    )
    op.create_table(
        "reactions",
        _reference("message_id", "messages.id", primary_key=True),
        sa.Column("emoji", sa.String(32), primary_key=True),
        _reference("user_id", "users.id", primary_key=True, index=True),
        *_timestamps(),
    )
    op.create_table(
        "read_states",
        _reference("user_id", "users.id", primary_key=True),
        _reference("room_id", "rooms.id", primary_key=True, index=True),
        sa.Column("last_read_id", sa.Integer(), nullable=False),
    )

    # Plain SQL, because Alembic would rebuild the table on SQLite, and dropping the old one
    # would delete every message with it.
    op.execute(
        "ALTER TABLE rooms ADD COLUMN category_id INTEGER"
        " CONSTRAINT fk_rooms_category_id_categories"
        " REFERENCES categories (id) ON DELETE SET NULL"
    )
    op.add_column(
        "rooms", sa.Column("position", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "rooms", sa.Column("is_private", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("messages", sa.Column("edited_at", sa.DateTime(timezone=True)))
    op.add_column(
        "users", sa.Column("status", sa.String(20), server_default="active", nullable=False)
    )
    op.add_column("users", sa.Column("ban_reason", sa.String(200)))
    _move_fixed_roles()
    # Names are compared in lowercase from here on.
    op.execute(
        "UPDATE users SET username = lower(username) WHERE NOT EXISTS (SELECT 1 FROM users AS other"
        " WHERE other.id <> users.id AND lower(other.username) = lower(users.username))"
    )
    op.drop_column("users", "role")
    op.drop_column("rooms", "required_role")


def _move_fixed_roles() -> None:
    """Turn the three built-in roles into ordinary ones with the same abilities."""
    roles = sa.table(
        "roles",
        sa.column("name", sa.String),
        sa.column("position", sa.Integer),
        sa.column("is_default", sa.Boolean),
        sa.column("permissions", sa.JSON),
    )
    op.bulk_insert(
        roles,
        [
            {"name": name, "position": position, "is_default": position == 0, "permissions": allowed}
            for position, name, allowed in (
                (0, "Everyone", _EVERYONE),
                (1, "Moderator", _MODERATOR),
                (2, "Admin", ["administrator"]),
            )
        ],
    )
    for old, new in (("moderator", "Moderator"), ("admin", "Admin")):
        op.execute(
            "INSERT INTO member_roles (user_id, role_id) SELECT users.id, roles.id"  # noqa: S608
            f" FROM users, roles WHERE users.role = '{old}' AND roles.name = '{new}'"
        )
    op.execute("UPDATE rooms SET position = id")
    op.execute(
        sa.text("UPDATE rooms SET is_private = :yes WHERE required_role <> 'normal'").bindparams(
            yes=True
        )
    )
    # Administrators see every channel, so only the moderators' ones need an entry.
    op.execute(
        "INSERT INTO room_roles (room_id, role_id) SELECT rooms.id, roles.id FROM rooms, roles"
        " WHERE rooms.required_role = 'moderator' AND roles.name = 'Moderator'"
    )


def downgrade() -> None:
    raise NotImplementedError("Restore a backup instead: this revision removed columns")
