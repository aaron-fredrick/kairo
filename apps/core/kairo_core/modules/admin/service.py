from datetime import UTC, datetime, timedelta

from kairo_core import VERSION
from kairo_core.modules.admin.schemas import (
    ActivityResponse,
    OverviewResponse,
    PeopleResponse,
    PersonReference,
    PersonResponse,
)
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.schemas import UserSummary
from kairo_core.modules.auth.service import AuthService
from kairo_core.modules.guild.permissions import Permission
from kairo_core.modules.guild.service import GuildService
from kairo_core.modules.media.service import MediaService
from kairo_core.modules.message.service import MessageService


class AdminService:
    """Gathers what the other modules know. Only administrators may ask."""

    def __init__(
        self,
        auth: AuthService,
        guild: GuildService,
        media: MediaService,
        messages: MessageService,
        audit: AuditService,
    ) -> None:
        self._auth = auth
        self._guild = guild
        self._media = media
        self._messages = messages
        self._audit = audit

    async def get_overview(
        self, user: User, online: set[int], checks: dict[str, bool]
    ) -> OverviewResponse:
        await self._require_administrator(user)
        since = datetime.now(UTC) - timedelta(days=1)
        people = await self._auth.get_users(online)
        guests_online = sum(person.is_anonymous for person in people.values())
        usage = await self._media.get_usage()
        return OverviewResponse(
            version=VERSION,
            members=len(await self._auth.list_registered()),
            guests_online=guests_online,
            members_online=len(people) - guests_online,
            messages=await self._messages.count(),
            messages_today=await self._messages.count(since),
            files=usage.files,
            files_bytes=usage.size_bytes,
            previews_waiting=len(await self._media.list_attachments_without_previews()),
            failed_sign_ins_today=await self._audit.count_since(Action.SIGN_IN_FAILED, since),
            checks=checks,
        )

    async def list_people(
        self, user: User, online: set[int], search: str, offset: int, limit: int
    ) -> PeopleResponse:
        await self._require_administrator(user)
        total, people = await self._auth.search_people(search, offset, limit)
        ids = [person.id for person in people]
        devices = await self._auth.count_sessions(ids)
        messages = await self._messages.count_by_sender(ids)
        return PeopleResponse(
            total=total,
            people=[
                PersonResponse(
                    **UserSummary.build(person).model_dump(),
                    is_owner=person.is_superadmin,
                    is_online=person.id in online,
                    status=person.status,
                    created_at=person.created_at,
                    last_seen_at=person.last_seen_at,
                    devices=devices.get(person.id, 0),
                    messages=messages.get(person.id, 0),
                )
                for person in people
            ],
        )

    async def list_activity(
        self, user: User, person_id: int | None, before_id: int | None, limit: int
    ) -> list[ActivityResponse]:
        await self._require_administrator(user)
        entries = await self._audit.list_entries(person_id, before_id, limit)
        ids = {id_ for entry in entries for id_ in (entry.actor_id, entry.target_id) if id_}
        people = await self._auth.get_users(ids)

        def refer(id_: int | None) -> PersonReference | None:
            person = people.get(id_) if id_ else None
            return PersonReference(id=person.id, username=person.username) if person else None

        return [
            ActivityResponse(
                id=entry.id,
                created_at=entry.created_at,
                action=entry.action,
                actor=refer(entry.actor_id),
                target=refer(entry.target_id),
                detail=entry.detail,
                trace_id=entry.trace_id,
            )
            for entry in entries
        ]

    async def _require_administrator(self, user: User) -> None:
        (await self._guild.get_member(user)).require(Permission.ADMINISTRATOR)
