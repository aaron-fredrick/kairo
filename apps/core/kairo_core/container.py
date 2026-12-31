"""Builds the parts of core that live as long as the process."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Self

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.config import Settings
from kairo_core.infra.database import Database
from kairo_core.infra.events import EventBus, LocalEventBus, RedisEventBus
from kairo_core.infra.rate_limit import LocalRateLimiter, RateLimiter, RedisRateLimiter
from kairo_core.infra.storage import FileStorage, open_storage
from kairo_core.modules.admin.service import AdminService
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.service import AuthService
from kairo_core.modules.auth.tokens import AccessTokens
from kairo_core.modules.guild.membership import MembershipService
from kairo_core.modules.guild.roles import RoleService
from kairo_core.modules.guild.service import GuildService
from kairo_core.modules.media.preview_queue import (
    LocalPreviewQueue,
    PreviewQueue,
    RedisPreviewQueue,
)
from kairo_core.modules.media.service import MediaService
from kairo_core.modules.message.service import MessageCollaborators, MessageService
from kairo_core.modules.realtime.presence import LocalPresence, Presence, RedisPresence
from kairo_core.observability.telemetry import trace_queries


@dataclass(frozen=True)
class Services:
    """The modules' services, sharing one database session."""

    auth: AuthService
    guild: GuildService
    roles: RoleService
    members: MembershipService
    media: MediaService
    messages: MessageService
    audit: AuditService
    admin: AdminService


class Container:
    def __init__(
        self, settings: Settings, database: Database, storage: FileStorage, redis: Redis | None
    ) -> None:
        self.settings = settings
        self.database = database
        self.storage = storage
        self.redis = redis
        # Known once the storage was checked, before the first request.
        self.storage_id = ""
        self.events: EventBus = RedisEventBus(redis) if redis else LocalEventBus()
        self.presence: Presence = RedisPresence(redis) if redis else LocalPresence()
        self.rate_limiter: RateLimiter = RedisRateLimiter(redis) if redis else LocalRateLimiter()
        # None if separate workers make the previews.
        self.local_previews: LocalPreviewQueue | None = None
        self.previews: PreviewQueue
        if redis and settings.external_worker:
            self.previews = RedisPreviewQueue(redis)
        else:
            self.previews = self.local_previews = LocalPreviewQueue(self._render_previews)
        self._tokens = AccessTokens(
            settings.jwt_secret.get_secret_value(),
            timedelta(minutes=settings.access_token_minutes),
        )

    @classmethod
    async def open(cls, settings: Settings) -> Self:
        database = Database(settings.database_url.get_secret_value())
        trace_queries(database.engine.sync_engine)
        redis = None
        try:
            if settings.should_auto_migrate:
                await database.migrate()
            storage = await open_storage(settings)
            if settings.redis_url:
                redis = Redis.from_url(settings.redis_url.get_secret_value(), decode_responses=True)
                await redis.ping()
            return cls(settings, database, storage, redis)
        except BaseException:
            if redis:
                await redis.aclose()
            await database.close()
            raise

    async def close(self) -> None:
        await self.events.close()
        if self.redis:
            await self.redis.aclose()
        await self.database.close()

    def build_services(self, db: AsyncSession) -> Services:
        audit = AuditService(db)
        auth = AuthService(db, self.settings, self._tokens, audit)
        guild = GuildService(db, self.events, audit)
        media = MediaService(db, self.storage)
        collaborators = MessageCollaborators(
            auth=auth,
            guild=guild,
            media=media,
            events=self.events,
            previews=self.previews,
            audit=audit,
        )
        messages = MessageService(db, collaborators)
        return Services(
            auth=auth,
            guild=guild,
            roles=RoleService(db, self.events, auth, guild, audit),
            members=MembershipService(db, self.settings, self.events, auth, guild, audit),
            media=media,
            messages=messages,
            audit=audit,
            admin=AdminService(auth, guild, media, messages, audit),
        )

    @asynccontextmanager
    async def open_services(self) -> AsyncIterator[Services]:
        async with self.database.sessions() as db:
            yield self.build_services(db)

    async def _render_previews(self, attachment_id: int) -> None:
        async with self.open_services() as services:
            attachment = await services.media.get_attachment(attachment_id)
            if attachment is None:
                return
            await services.media.ensure_previews(attachment)
            await services.messages.announce_previews(attachment)
