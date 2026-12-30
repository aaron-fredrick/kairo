from enum import StrEnum


class Permission(StrEnum):
    """What a role may allow. Seeing a channel is decided by the channel, not here."""

    ADMINISTRATOR = "administrator"  # everything below, in every channel
    MANAGE_SERVER = "manage_server"
    MANAGE_CHANNELS = "manage_channels"
    MANAGE_ROLES = "manage_roles"
    CREATE_INVITES = "create_invites"
    KICK_MEMBERS = "kick_members"
    BAN_MEMBERS = "ban_members"
    MANAGE_MESSAGES = "manage_messages"
    SEND_MESSAGES = "send_messages"
    ATTACH_FILES = "attach_files"
    ADD_REACTIONS = "add_reactions"
