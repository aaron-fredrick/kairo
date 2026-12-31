import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.config import Settings
from kairo_core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from kairo_core.infra.events import EventBus, publish_server_changed
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import AccountStatus, User
from kairo_core.modules.auth.service import AuthService, SignedIn
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.models import Invite, JoinPolicy, MemberRole
from kairo_core.modules.guild.permissions import Permission
from kairo_core.modules.guild.service import GuildService

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Admission:
    """What someone shows at the door."""

    server_password: str | None = None
    invite_code: str | None = None


class MembershipService:
    """Joining and leaving: invites, sign-in, kicking and banning."""

    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        events: EventBus,
        auth: AuthService,
        guild: GuildService,
        audit: AuditService,
    ) -> None:
        self._db = db
        self._settings = settings
        self._events = events
        self._auth = auth
        self._guild = guild
        self._audit = audit

    # -- Joining ---------------------------------------------------------------------------------

    async def join_as_guest(self, admission: Admission) -> SignedIn:
        if not (await self._guild.get_settings()).allow_guests:
            raise ForbiddenError("This server does not accept guests, please create an account")
        await self._admit(admission)
        return await self._auth.sign_in(await self._auth.create_guest(), Action.JOINED)

    async def register(self, username: str, password: str, admission: Admission) -> SignedIn:
        await self._admit(admission)
        user = await self._auth.create_account(username, password)
        signed_in = await self._auth.sign_in(user, Action.ACCOUNT_CREATED)
        await publish_server_changed(self._events)
        return signed_in

    async def login(self, username: str, password: str, admission: Admission) -> SignedIn:
        user = await self._auth.check_credentials(username, password)
        if user.status is AccountStatus.BANNED:
            raise ForbiddenError("You are banned from this server")
        if user.status is AccountStatus.REMOVED:
            # Kicked people keep their account, but come back in like everyone else.
            await self._admit(admission)
            user.status = AccountStatus.ACTIVE
            signed_in = await self._auth.sign_in(user)
            await publish_server_changed(self._events)
            return signed_in
        return await self._auth.sign_in(user)

    async def _admit(self, admission: Admission) -> None:
        if admission.invite_code:
            await self._use_invite(admission.invite_code)
            return
        if (await self._guild.get_settings()).join_policy == JoinPolicy.INVITE_ONLY:
            raise ForbiddenError("You need an invite to join this server")
        required = self._settings.server_password
        supplied = (admission.server_password or "").encode()
        if required and not secrets.compare_digest(supplied, required.get_secret_value().encode()):
            raise UnauthorizedError("Invalid server password")

    async def _use_invite(self, code: str) -> None:
        # One conditional update, so the last use cannot be taken twice.
        used = await self._db.scalar(
            update(Invite)
            .where(Invite.code == code, *_still_valid())
            .values(uses=Invite.uses + 1)
            .returning(Invite.code)
            .execution_options(synchronize_session=False)
        )
        if used is None:
            raise ForbiddenError("This invite is invalid or has expired")

    # -- Invites ---------------------------------------------------------------------------------

    async def create_invite(
        self, user: User, valid_for: timedelta | None, max_uses: int | None
    ) -> Invite:
        await self._require(user, Permission.CREATE_INVITES)
        invite = Invite(
            code=secrets.token_urlsafe(9),
            created_by=user.id,
            expires_at=datetime.now(UTC) + valid_for if valid_for else None,
            max_uses=max_uses,
            uses=0,
        )
        self._db.add(invite)
        self._audit.record(Action.INVITE_CREATED, user.id)
        await self._db.commit()
        logger.info("invite_created", created_by=user.id)
        return invite

    async def list_invites(self, user: User) -> list[Invite]:
        """Return the valid invites: all of them for server managers, otherwise one's own."""
        member = await self._require(user, Permission.CREATE_INVITES)
        query = select(Invite).where(*_still_valid()).order_by(Invite.created_at.desc())
        if not member.can(Permission.MANAGE_SERVER):
            query = query.where(Invite.created_by == user.id)
        return list(await self._db.scalars(query))

    async def delete_invite(self, user: User, code: str) -> None:
        invite = await self._db.get(Invite, code)
        member = await self._guild.get_member(user)
        is_own = invite is not None and invite.created_by == user.id
        if invite is None or not (is_own or member.can(Permission.MANAGE_SERVER)):
            raise NotFoundError("Invite not found")
        await self._db.delete(invite)
        self._audit.record(Action.INVITE_DELETED, user.id, target_id=invite.created_by)
        await self._db.commit()

    async def is_valid_invite(self, code: str) -> bool:
        query = select(Invite.code).where(Invite.code == code, *_still_valid())
        return await self._db.scalar(query) is not None

    # -- Removing people -------------------------------------------------------------------------

    async def kick(self, user: User, member_id: int) -> None:
        target = await self._require_target(user, member_id, Permission.KICK_MEMBERS)
        self._audit.record(Action.MEMBER_KICKED, user.id, target_id=member_id)
        await self._remove(target, AccountStatus.REMOVED)
        logger.info("member_kicked", user_id=member_id, kicked_by=user.id)

    async def ban(self, user: User, member_id: int, reason: str | None) -> None:
        target = await self._require_target(user, member_id, Permission.BAN_MEMBERS)
        target.ban_reason = reason
        # The invites a banned person made would let them straight back in.
        await self._db.execute(delete(Invite).where(Invite.created_by == member_id))
        self._audit.record(Action.MEMBER_BANNED, user.id, target_id=member_id, detail=reason)
        await self._remove(target, AccountStatus.BANNED)
        logger.info("member_banned", user_id=member_id, banned_by=user.id)

    async def unban(self, user: User, member_id: int) -> None:
        await self._require(user, Permission.BAN_MEMBERS)
        banned = {member.id: member for member in await self._auth.list_banned()}
        if member_id not in banned:
            raise NotFoundError("This person is not banned")
        banned[member_id].status = AccountStatus.REMOVED
        banned[member_id].ban_reason = None
        self._audit.record(Action.MEMBER_UNBANNED, user.id, target_id=member_id)
        await self._db.commit()
        logger.info("member_unbanned", user_id=member_id, unbanned_by=user.id)

    async def list_banned(self, user: User) -> list[User]:
        await self._require(user, Permission.BAN_MEMBERS)
        return await self._auth.list_banned()

    async def reset_password(self, user: User, member_id: int) -> str:
        """Give someone who forgot it a new password, and return it."""
        target = await self._require_target(user, member_id, Permission.ADMINISTRATOR)
        self._audit.record(Action.PASSWORD_RESET, user.id, target_id=member_id)
        password = await self._auth.reset_password(target)
        await publish_server_changed(self._events, user_id=member_id)
        logger.info("password_reset", user_id=member_id, reset_by=user.id)
        return password

    async def _require_target(self, user: User, member_id: int, permission: Permission) -> User:
        actor = await self._require(user, permission)
        target = await self._auth.get_active_user(member_id)
        actor.require_outranks(await self._guild.get_member(target))
        return target

    async def _remove(self, target: User, status: AccountStatus) -> None:
        target.status = status
        await self._db.execute(delete(MemberRole).where(MemberRole.user_id == target.id))
        await self._auth.end_sessions(target)
        await self._db.commit()
        # First close their connections, then tell everyone else.
        await publish_server_changed(self._events, user_id=target.id)
        await publish_server_changed(self._events)

    async def _require(self, user: User, permission: Permission) -> Member:
        member = await self._guild.get_member(user)
        member.require(permission)
        return member


def _still_valid() -> tuple:
    return (
        or_(Invite.expires_at.is_(None), Invite.expires_at > datetime.now(UTC)),
        or_(Invite.max_uses.is_(None), Invite.uses < Invite.max_uses),
    )
