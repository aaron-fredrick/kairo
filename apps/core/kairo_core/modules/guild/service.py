from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.errors import ConflictError, InvalidRequestError, NotFoundError
from kairo_core.infra.database import MAX_ID, lock_until_commit
from kairo_core.infra.events import EventBus, publish_server_changed
from kairo_core.infra.storage import FileStorage
from kairo_core.infra.storage_identity import label_storage, read_storage_id, require_storage
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import User
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.models import (
    Category,
    JoinPolicy,
    MemberRole,
    Role,
    Room,
    RoomRole,
    ServerSettings,
)
from kairo_core.modules.guild.permissions import Permission

logger = structlog.get_logger(__name__)

_SETTINGS_ID = 1


@dataclass(frozen=True)
class RoomDetails:
    name: str
    description: str | None
    category_id: int | None
    is_private: bool
    # Who may see it if it is private.
    role_ids: frozenset[int]


@dataclass(frozen=True)
class CategoryLayout:
    """A category and its channels, in order. Without an ID: the channels outside categories."""

    category_id: int | None
    room_ids: list[int]


class GuildService:
    """Settings, channels and membership. The only place that decides who may see a channel."""

    def __init__(self, db: AsyncSession, events: EventBus, audit: AuditService) -> None:
        self._db = db
        self._events = events
        self._audit = audit

    # -- Members ---------------------------------------------------------------------------------

    async def get_member(self, user: User) -> Member:
        return (await self.get_members([user]))[0]

    async def get_members(self, users: Iterable[User]) -> list[Member]:
        users = list(users)
        roles = {role.id: role for role in await self.list_roles()}
        default = tuple(role for role in roles.values() if role.is_default)
        assigned: dict[int, list[Role]] = defaultdict(list)
        query = select(MemberRole).where(MemberRole.user_id.in_([user.id for user in users]))
        for entry in await self._db.scalars(query):
            assigned[entry.user_id].append(roles[entry.role_id])
        return [Member(user, (*assigned[user.id], *default)) for user in users]

    async def list_roles(self) -> list[Role]:
        """Return every role, highest first."""
        return list(await self._db.scalars(select(Role).order_by(Role.position.desc())))

    # -- Seeing channels -------------------------------------------------------------------------

    async def list_visible_rooms(self, user: User) -> list[Room]:
        member = await self.get_member(user)
        rooms = await self._db.scalars(select(Room).order_by(Room.position, Room.id))
        allowed = await self.list_room_roles()
        return [room for room in rooms if _may_see(member, room, allowed[room.id])]

    async def require_visible_room(self, user: User, room_id: int) -> Room:
        # PostgreSQL would refuse a number that no ID can have.
        room = await self._db.get(Room, room_id) if 0 < room_id <= MAX_ID else None
        # A hidden channel and a missing one look the same, so hidden ones are not revealed.
        if room is None or (
            room.is_private
            and not _may_see(
                await self.get_member(user), room, (await self.list_room_roles())[room_id]
            )
        ):
            raise NotFoundError("Channel not found")
        return room

    async def list_room_roles(self) -> dict[int, set[int]]:
        """Return the roles that may see each private channel."""
        allowed: dict[int, set[int]] = defaultdict(set)
        for entry in await self._db.scalars(select(RoomRole)):
            allowed[entry.room_id].add(entry.role_id)
        return allowed

    # -- Managing channels -----------------------------------------------------------------------

    async def create_room(self, user: User, details: RoomDetails) -> Room:
        member = await self._require(user, Permission.MANAGE_CHANNELS)
        await self._check_details(member, details)
        last = await self._db.scalar(select(func.max(Room.position)))
        room = Room(position=0 if last is None else last + 1)
        self._db.add(room)
        await self._save_details(user, room, details, Action.CHANNEL_CREATED)
        logger.info("room_created", room_id=room.id, created_by=user.id)
        return room

    async def update_room(self, user: User, room_id: int, details: RoomDetails) -> Room:
        member = await self._require(user, Permission.MANAGE_CHANNELS)
        room = await self.require_visible_room(user, room_id)
        await self._check_details(member, details)
        await self._save_details(user, room, details, Action.CHANNEL_UPDATED)
        return room

    async def delete_room(self, user: User, room_id: int) -> None:
        await self._require(user, Permission.MANAGE_CHANNELS)
        room = await self.require_visible_room(user, room_id)
        await self._db.delete(room)
        self._audit.record(Action.CHANNEL_DELETED, user.id, detail=room.name)
        await self._commit()
        logger.info("room_deleted", room_id=room_id, deleted_by=user.id)

    async def _check_details(self, member: Member, details: RoomDetails) -> None:
        if details.category_id and await self._db.get(Category, details.category_id) is None:
            raise NotFoundError("Category not found")
        if not details.is_private:
            return
        if details.role_ids - {role.id for role in await self.list_roles()}:
            raise NotFoundError("Role not found")
        if not member.is_administrator and not details.role_ids & member.role_ids:
            raise InvalidRequestError("Choose at least one of your own roles, or you lose access")

    async def _save_details(
        self, user: User, room: Room, details: RoomDetails, action: Action
    ) -> None:
        room.name = details.name
        room.description = details.description
        room.category_id = details.category_id
        room.is_private = details.is_private
        try:
            await self._db.flush()
        except IntegrityError as error:
            await self._db.rollback()
            raise ConflictError("A channel with this name already exists") from error
        await self._db.execute(delete(RoomRole).where(RoomRole.room_id == room.id))
        if details.is_private:
            self._db.add_all(RoomRole(room_id=room.id, role_id=role) for role in details.role_ids)
        self._audit.record(action, user.id, detail=room.name)
        await self._commit()

    # -- Categories ------------------------------------------------------------------------------

    async def list_categories(self) -> list[Category]:
        return list(await self._db.scalars(select(Category).order_by(Category.position)))

    async def create_category(self, user: User, name: str) -> Category:
        await self._require(user, Permission.MANAGE_CHANNELS)
        last = await self._db.scalar(select(func.max(Category.position)))
        category = Category(name=name, position=0 if last is None else last + 1)
        self._db.add(category)
        self._audit.record(Action.CATEGORY_CREATED, user.id, detail=name)
        await self._commit()
        return category

    async def rename_category(self, user: User, category_id: int, name: str) -> Category:
        await self._require(user, Permission.MANAGE_CHANNELS)
        category = await self._require_category(category_id)
        category.name = name
        self._audit.record(Action.CATEGORY_UPDATED, user.id, detail=name)
        await self._commit()
        return category

    async def delete_category(self, user: User, category_id: int) -> None:
        """Remove a category. Its channels stay, outside any category."""
        await self._require(user, Permission.MANAGE_CHANNELS)
        category = await self._require_category(category_id)
        await self._db.delete(category)
        self._audit.record(Action.CATEGORY_DELETED, user.id, detail=category.name)
        await self._commit()

    async def arrange(self, user: User, layout: list[CategoryLayout]) -> None:
        """Put categories and channels in the given order.

        Channels the caller does not mention, such as hidden ones, keep their place at the end.
        """
        await self._require(user, Permission.MANAGE_CHANNELS)
        visible = {room.id: room for room in await self.list_visible_rooms(user)}
        position = 0
        for index, group in enumerate(layout):
            if group.category_id is not None:
                (await self._require_category(group.category_id)).position = index
            for room_id in group.room_ids:
                if room_id not in visible:
                    raise NotFoundError("Channel not found")
                room = visible.pop(room_id)
                room.category_id = group.category_id
                room.position = position
                position += 1
        await self._commit()

    async def _require_category(self, category_id: int) -> Category:
        category = await self._db.get(Category, category_id)
        if category is None:
            raise NotFoundError("Category not found")
        return category

    # -- Settings --------------------------------------------------------------------------------

    async def get_settings(self) -> ServerSettings:
        return await self._db.get_one(ServerSettings, _SETTINGS_ID)

    async def update_settings(
        self, user: User, name: str, join_policy: JoinPolicy, allow_guests: bool
    ) -> ServerSettings:
        await self._require(user, Permission.MANAGE_SERVER)
        settings = await self.get_settings()
        settings.name = name
        settings.join_policy = join_policy
        settings.allow_guests = allow_guests
        self._audit.record(Action.SETTINGS_CHANGED, user.id)
        await self._commit()
        return settings

    async def prepare_new_server(self) -> None:
        """Give a new server its settings and first channels. Later starts change nothing."""
        if await self._db.get(ServerSettings, _SETTINGS_ID):
            return
        self._db.add(
            ServerSettings(
                id=_SETTINGS_ID, name="Kairo", join_policy=JoinPolicy.OPEN, allow_guests=True
            )
        )
        try:
            # When several copies start at once, the others wait here until the first is done.
            await self._db.flush()
        except IntegrityError:
            await self._db.rollback()
            return
        if await self._db.scalar(select(func.count()).select_from(Room)) == 0:
            moderators = (
                await self._db.scalars(select(Role).where(Role.name == "Moderator"))
            ).one()
            self._db.add(Room(name="public", description="For everyone", position=0))
            staff = Room(name="moderators", description="For the team", position=1, is_private=True)
            self._db.add(staff)
            await self._db.flush()
            self._db.add(RoomRole(room_id=staff.id, role_id=moderators.id))
        await self._db.commit()

    async def check_storage(self, storage: FileStorage) -> str:
        """Return the ID of the server's file storage; raise if this is a different one."""
        # Copies of core that start together must agree on one ID.
        await lock_until_commit(self._db, "storage")
        settings = await self.get_settings()
        await self._db.refresh(settings)
        if settings.storage_id is None:
            settings.storage_id = await read_storage_id(storage) or await label_storage(storage)
        else:
            await require_storage(storage, settings.storage_id)
        await self._db.commit()
        return settings.storage_id

    async def accept_storage(self, storage: FileStorage) -> None:
        """Make this the server's file storage, after its files were moved."""
        settings = await self.get_settings()
        settings.storage_id = await read_storage_id(storage) or await label_storage(
            storage, settings.storage_id
        )
        await self._db.commit()

    async def _require(self, user: User, permission: Permission) -> Member:
        member = await self.get_member(user)
        member.require(permission)
        return member

    async def _commit(self) -> None:
        await self._db.commit()
        await publish_server_changed(self._events)


def _may_see(member: Member, room: Room, allowed_role_ids: set[int]) -> bool:
    return (
        not room.is_private or member.is_administrator or bool(allowed_role_ids & member.role_ids)
    )
