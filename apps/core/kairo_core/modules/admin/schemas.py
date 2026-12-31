from datetime import datetime

from pydantic import BaseModel

from kairo_core.modules.auth.models import AccountStatus
from kairo_core.modules.auth.schemas import UserSummary


class OverviewResponse(BaseModel):
    version: str
    members: int
    guests_online: int
    members_online: int
    messages: int
    messages_today: int
    files: int
    files_bytes: int
    previews_waiting: int
    failed_sign_ins_today: int
    # What core depends on, and whether it answers.
    checks: dict[str, bool]


class PersonResponse(UserSummary):
    is_owner: bool
    is_online: bool
    status: AccountStatus
    created_at: datetime
    # Null for someone who has not been here since this is recorded.
    last_seen_at: datetime | None
    # Where they are signed in.
    devices: int
    messages: int


class PeopleResponse(BaseModel):
    total: int
    people: list[PersonResponse]


class PersonReference(BaseModel):
    id: int
    username: str


class ActivityResponse(BaseModel):
    id: int
    created_at: datetime
    action: str
    actor: PersonReference | None
    target: PersonReference | None
    detail: str | None
    trace_id: str | None
