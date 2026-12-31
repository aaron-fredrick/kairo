from dataclasses import dataclass

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.errors import ForbiddenError, InvalidRequestError, NotFoundError
from kairo_core.infra.events import EventBus, publish_server_changed
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.service import AuthService
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.models import MemberRole, Role
from kairo_core.modules.guild.permissions import Permission
from kairo_core.modules.guild.service import GuildService

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class RoleDetails:
    name: str
    color: str | None
    permissions: frozenset[Permission]


class RoleService:
    """Roles and who has them. Nobody can hand out more than they have themselves."""

    def __init__(
        self,
        db: AsyncSession,
        events: EventBus,
        auth: AuthService,
        guild: GuildService,
        audit: AuditService,
    ) -> None:
        self._db = db
        self._events = events
        self._auth = auth
        self._guild = guild
        self._audit = audit

    async def create(self, user: User, details: RoleDetails) -> Role:
        """Add a role, below all others except the default one."""
        actor = await self._require_manager(user)
        if actor.rank < 1:
            raise ForbiddenError("You need a role of your own to manage roles")
        _require_may_change(actor, details.permissions)
        # Making room also moves the actor's own role up, so it stays above the new one.
        await self._db.execute(
            update(Role).where(Role.position >= 1).values(position=Role.position + 1)
        )
        role = Role(name=details.name, color=details.color, position=1)
        role.permissions = sorted(details.permissions)
        self._db.add(role)
        self._audit.record(Action.ROLE_CREATED, user.id, detail=role.name)
        await self._commit()
        logger.info("role_created", role_id=role.id, created_by=user.id)
        return role

    async def update(self, user: User, role_id: int, details: RoleDetails) -> Role:
        actor = await self._require_manager(user)
        role = await self._require_lower_role(actor, role_id)
        _require_may_change(actor, details.permissions ^ frozenset(role.permissions))
        role.name = details.name
        role.color = details.color
        role.permissions = sorted(details.permissions)
        self._audit.record(Action.ROLE_UPDATED, user.id, detail=role.name)
        await self._commit()
        logger.info("role_updated", role_id=role.id, updated_by=user.id)
        return role

    async def delete(self, user: User, role_id: int) -> None:
        role = await self._require_lower_role(await self._require_manager(user), role_id)
        if role.is_default:
            raise InvalidRequestError("Everyone has this role, so it cannot be deleted")
        await self._db.delete(role)
        self._audit.record(Action.ROLE_DELETED, user.id, detail=role.name)
        await self._commit()
        logger.info("role_deleted", role_id=role_id, deleted_by=user.id)

    async def arrange(self, user: User, role_ids: list[int]) -> None:
        """Set the ranking, highest first. The default role always stays last."""
        actor = await self._require_manager(user)
        roles = {role.id: role for role in await self._guild.list_roles() if not role.is_default}
        if sorted(role_ids) != sorted(roles):
            raise InvalidRequestError("The list must contain every role once")
        for position, role_id in enumerate(reversed(role_ids), start=1):
            role = roles[role_id]
            if role.position != position and max(role.position, position) >= actor.rank:
                raise ForbiddenError("You can only move roles below your own")
            role.position = position
        self._audit.record(Action.ROLES_ARRANGED, user.id)
        await self._commit()

    async def set_member_roles(self, user: User, member_id: int, role_ids: set[int]) -> None:
        actor = await self._require_manager(user)
        target_user = await self._auth.get_active_user(member_id)
        if target_user.is_anonymous:
            raise InvalidRequestError("Guests need an account before they can have a role")
        target = await self._guild.get_member(target_user)
        if target.user.id != user.id:
            actor.require_outranks(target)

        current = {role.id for role in target.roles if not role.is_default}
        for role_id in current ^ role_ids:
            if (await self._require_lower_role(actor, role_id)).is_default:
                raise InvalidRequestError("Everyone has this role already")
        await self._db.execute(delete(MemberRole).where(MemberRole.user_id == member_id))
        self._db.add_all(MemberRole(user_id=member_id, role_id=role_id) for role_id in role_ids)
        names = [role.name for role in await self._guild.list_roles() if role.id in role_ids]
        self._audit.record(
            Action.MEMBER_ROLES_SET,
            user.id,
            target_id=member_id,
            detail=", ".join(names) or "no roles",
        )
        await self._commit()
        logger.info("member_roles_set", user_id=member_id, set_by=user.id)

    async def _require_manager(self, user: User) -> Member:
        member = await self._guild.get_member(user)
        member.require(Permission.MANAGE_ROLES)
        return member

    async def _require_lower_role(self, actor: Member, role_id: int) -> Role:
        role = await self._db.scalar(select(Role).where(Role.id == role_id))
        if role is None:
            raise NotFoundError("Role not found")
        if role.position >= actor.rank:
            raise ForbiddenError("You can only change roles below your own")
        return role

    async def _commit(self) -> None:
        await self._db.commit()
        await publish_server_changed(self._events)


def _require_may_change(actor: Member, permissions: frozenset[str]) -> None:
    if permissions - actor.permissions:
        raise ForbiddenError("You can only change permissions that you have yourself")
