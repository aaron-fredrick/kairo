import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, distinct, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.config import Settings
from kairo_core.errors import (
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    UnauthorizedError,
    UnavailableError,
)
from kairo_core.infra.database import lock_until_commit
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import AccountStatus, Session, User
from kairo_core.modules.auth.tokens import (
    AccessClaims,
    AccessTokens,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from kairo_core.modules.auth.usernames import generate_guest_username

logger = structlog.get_logger(__name__)

SUPERADMIN_USERNAME = "admin"
_USERNAME_ATTEMPTS = 20

# Compared against when the account does not exist, so both cases take the same time.
_DUMMY_HASH = "$2b$12$C6UzMDM.H6dfI/f/IKcEeO7ZQ3H0zN8lZ7rJ0s4xk8y3Yd8m3b1aK"


@dataclass(frozen=True)
class SignedIn:
    user: User
    access_token: str
    refresh_token: str
    expires_in: int


class AuthService:
    def __init__(
        self, db: AsyncSession, settings: Settings, tokens: AccessTokens, audit: AuditService
    ) -> None:
        self._db = db
        self._settings = settings
        self._tokens = tokens
        self._audit = audit

    async def create_guest(self) -> User:
        await self._check_guest_capacity()
        # Every guest gets a new account. Reusing one would hand over its private messages.
        for _ in range(_USERNAME_ATTEMPTS):
            user = User(username=generate_guest_username(), is_anonymous=True)
            if await self._try_add(user):
                return user
        raise UnavailableError("Could not find a free username, please try again")

    async def create_account(self, username: str, password: str) -> User:
        user = User(username=username.lower(), hashed_password=await hash_password(password))
        if not await self._try_add(user):
            raise ConflictError("This username is taken")
        logger.info("account_created", user_id=user.id)
        return user

    async def claim_account(self, guest: User, username: str, password: str) -> None:
        """Turn a guest into a registered user, who keeps everything they did as a guest."""
        if not guest.is_anonymous:
            raise InvalidRequestError("You already have an account")
        self._audit.record(Action.ACCOUNT_CREATED, guest.id, detail=f"was {guest.username}")
        guest.username = username.lower()
        guest.hashed_password = await hash_password(password)
        guest.is_anonymous = False
        try:
            await self._db.commit()
        except IntegrityError as error:
            await self._db.rollback()
            raise ConflictError("This username is taken") from error
        logger.info("account_created", user_id=guest.id)

    async def check_credentials(self, username: str, password: str) -> User:
        user = await self.find_by_username(username.lower())
        hashed = user.hashed_password if user else None
        is_valid = await verify_password(password, hashed or _DUMMY_HASH)
        if user is None or hashed is None or not is_valid:
            logger.warning("login_failed")
            if user:
                self._audit.record(Action.SIGN_IN_FAILED, None, target_id=user.id)
                await self._db.commit()
            raise UnauthorizedError("Invalid username or password")
        return user

    async def check_current_password(self, user: User, password: str) -> None:
        # Not "unauthorized": that would tell apps that the session is over.
        if not await verify_password(password, user.hashed_password or _DUMMY_HASH):
            raise InvalidRequestError("Your current password is wrong")

    async def change_password(self, user: User, session_id: str, password: str) -> None:
        """Set a new password and sign out every other device."""
        user.hashed_password = await hash_password(password)
        await self._db.execute(
            delete(Session).where(Session.user_id == user.id, Session.id != session_id)
        )
        self._audit.record(Action.PASSWORD_CHANGED, user.id)
        await self._db.commit()

    async def reset_password(self, user: User) -> str:
        """Replace a forgotten password with a generated one and sign out everywhere."""
        if user.is_anonymous:
            raise InvalidRequestError("Guests have no password")
        password = secrets.token_urlsafe(12)
        user.hashed_password = await hash_password(password)
        await self.end_sessions(user)
        await self._db.commit()
        return password

    async def end_sessions(self, user: User) -> None:
        await self._db.execute(delete(Session).where(Session.user_id == user.id))

    async def refresh(self, refresh_token: str) -> SignedIn:
        """Exchange a refresh token for a new pair. Each refresh token works once."""
        replacement = new_refresh_token()
        # One conditional update, so two simultaneous refreshes cannot both succeed.
        row = (
            await self._db.execute(
                update(Session)
                .where(
                    Session.refresh_hash == hash_refresh_token(refresh_token),
                    Session.expires_at > datetime.now(UTC),
                )
                .values(refresh_hash=hash_refresh_token(replacement), expires_at=self._expiry())
                .returning(Session.id, Session.user_id)
                .execution_options(synchronize_session=False)
            )
        ).one_or_none()
        if row is None:
            raise UnauthorizedError("Session expired, please join again")
        user = await self._db.get_one(User, row.user_id)
        user.last_seen_at = datetime.now(UTC)
        await self._db.commit()
        return self._signed_in(user, row.id, replacement)

    async def logout(self, user: User, session_id: str) -> None:
        await self._db.execute(delete(Session).where(Session.id == session_id))
        user.last_seen_at = datetime.now(UTC)
        self._audit.record(Action.SIGNED_OUT, user.id)
        await self._db.commit()

    async def authenticate(self, access_token: str) -> tuple[User, str]:
        """Return the token's user and session id, or raise if either is no longer valid."""
        claims = self._tokens.verify(access_token)
        return await self.require_session(claims.session_id, claims.user_id), claims.session_id

    async def require_session(self, session_id: str, user_id: int) -> User:
        user = await self._db.scalar(
            select(User)
            .join(Session, Session.user_id == User.id)
            .where(
                Session.id == session_id,
                User.id == user_id,
                User.status == AccountStatus.ACTIVE,
                Session.expires_at > datetime.now(UTC),
            )
        )
        if user is None:
            raise UnauthorizedError("Session expired, please join again")
        return user

    async def find_by_username(self, username: str) -> User | None:
        return await self._db.scalar(select(User).where(User.username == username))

    async def get_users(self, user_ids: Iterable[int]) -> dict[int, User]:
        ids = set(user_ids)
        if not ids:
            return {}
        users = await self._db.scalars(select(User).where(User.id.in_(ids)))
        return {user.id: user for user in users}

    async def get_active_user(self, user_id: int) -> User:
        user = await self._db.get(User, user_id)
        if user is None or user.status is not AccountStatus.ACTIVE:
            raise NotFoundError("Member not found")
        return user

    async def list_registered(self) -> list[User]:
        query = select(User).where(
            User.is_anonymous.is_(False), User.status == AccountStatus.ACTIVE
        )
        return list(await self._db.scalars(query))

    async def count_registered(self) -> int:
        query = (
            select(func.count())
            .select_from(User)
            .where(User.is_anonymous.is_(False), User.status == AccountStatus.ACTIVE)
        )
        return await self._db.scalar(query) or 0

    async def list_banned(self) -> list[User]:
        query = select(User).where(User.status == AccountStatus.BANNED).order_by(User.username)
        return list(await self._db.scalars(query))

    async def search_people(self, search: str, offset: int, limit: int) -> tuple[int, list[User]]:
        """Return how many names contain the text, and some of them; last seen first."""
        matches = User.username.contains(search.strip().lower(), autoescape=True)
        total = await self._db.scalar(select(func.count()).select_from(User).where(matches))
        query = (
            select(User)
            .where(matches)
            .order_by(User.last_seen_at.desc().nulls_last(), User.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return total or 0, list(await self._db.scalars(query))

    async def count_sessions(self, user_ids: Iterable[int]) -> dict[int, int]:
        rows = await self._db.execute(
            select(Session.user_id, func.count())
            .where(Session.user_id.in_(user_ids), Session.expires_at > datetime.now(UTC))
            .group_by(Session.user_id)
        )
        return {user_id: count for user_id, count in rows}

    async def set_avatar(self, user: User, avatar_hash: str) -> None:
        user.pfp_hash = avatar_hash
        await self._db.commit()

    async def ensure_superadmin(self) -> None:
        """Create the first admin on a new server. An existing password is never changed."""
        if await self.find_by_username(SUPERADMIN_USERNAME):
            return
        self._db.add(
            User(
                username=SUPERADMIN_USERNAME,
                hashed_password=await hash_password(
                    self._settings.admin_password.get_secret_value()
                ),
                is_superadmin=True,
            )
        )
        try:
            await self._db.commit()
        except IntegrityError:
            await self._db.rollback()  # another copy of core created it first

    async def delete_expired_sessions(self) -> None:
        await self._db.execute(delete(Session).where(Session.expires_at <= datetime.now(UTC)))
        await self._db.commit()

    async def _check_guest_capacity(self) -> None:
        limit = self._settings.guest_limit
        if limit is None:
            return
        # Otherwise guests who join at the same moment would all see the same free place.
        await lock_until_commit(self._db, "guest_capacity")
        # Sessions last for weeks, so count only guests whose app is still refreshing its token.
        active_since = datetime.now(UTC) - 2 * timedelta(
            minutes=self._settings.access_token_minutes
        )
        active = await self._db.scalar(
            select(func.count(distinct(Session.user_id)))
            .join(User, User.id == Session.user_id)
            .where(User.is_anonymous.is_(True), Session.updated_at > active_since)
        )
        if active is not None and active >= limit:
            raise UnavailableError("Server is full, please try again later")

    async def _try_add(self, user: User) -> bool:
        """Add an account; return False if its name is taken."""
        try:
            async with self._db.begin_nested():
                self._db.add(user)
            return True
        except IntegrityError:
            return False  # the savepoint keeps the transaction usable

    async def sign_in(self, user: User, action: Action = Action.SIGNED_IN) -> SignedIn:
        refresh_token = new_refresh_token()
        session_id = secrets.token_hex(16)
        self._db.add(
            Session(
                id=session_id,
                user_id=user.id,
                refresh_hash=hash_refresh_token(refresh_token),
                expires_at=self._expiry(),
            )
        )
        user.last_seen_at = datetime.now(UTC)
        self._audit.record(action, user.id)
        await self._db.commit()
        logger.info("signed_in", user_id=user.id)
        return self._signed_in(user, session_id, refresh_token)

    def _signed_in(self, user: User, session_id: str, refresh_token: str) -> SignedIn:
        claims = AccessClaims(user_id=user.id, session_id=session_id)
        return SignedIn(
            user=user,
            access_token=self._tokens.issue(claims),
            refresh_token=refresh_token,
            expires_in=self._settings.access_token_minutes * 60,
        )

    def _expiry(self) -> datetime:
        return datetime.now(UTC) + timedelta(days=self._settings.session_days)
