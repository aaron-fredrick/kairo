from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.schemas import UserSummary
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.models import JoinPolicy
from kairo_core.modules.guild.permissions import Permission
from kairo_core.modules.guild.roles import RoleDetails
from kairo_core.modules.guild.service import RoomDetails

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

_YEAR_IN_HOURS = 24 * 365


class _FromModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SettingsBody(_FromModel):
    name: Name
    join_policy: JoinPolicy
    allow_guests: bool


class RoleRequest(BaseModel):
    name: Name
    color: Annotated[str, StringConstraints(pattern="^#[0-9a-fA-F]{6}$")] | None = None
    permissions: frozenset[Permission]

    def to_details(self) -> RoleDetails:
        return RoleDetails(self.name, self.color, self.permissions)


class RoleResponse(_FromModel):
    id: int
    name: str
    color: str | None
    position: int
    is_default: bool
    permissions: list[Permission]


class RoleOrderRequest(BaseModel):
    role_ids: list[int] = Field(description="Every role except the default one, highest first")


class MemberRolesRequest(BaseModel):
    role_ids: set[int]


class RoomRequest(BaseModel):
    name: Name
    description: Description | None = None
    category_id: int | None = None
    is_private: bool = False
    role_ids: frozenset[int] = Field(
        default=frozenset(), description="Who may see it if it is private"
    )

    def to_details(self) -> RoomDetails:
        return RoomDetails(**dict(self))


class RoomResponse(_FromModel):
    id: int
    name: str
    description: str | None
    category_id: int | None
    is_private: bool


class RoomState(RoomResponse):
    role_ids: list[int]
    last_message_id: int | None
    last_read_id: int | None
    is_unread: bool


class CategoryRequest(BaseModel):
    name: Name


class CategoryResponse(_FromModel):
    id: int
    name: str


class CategoryLayoutRequest(BaseModel):
    category_id: int | None
    room_ids: list[int]


class LayoutRequest(BaseModel):
    layout: list[CategoryLayoutRequest]


class MemberResponse(UserSummary):
    role_ids: list[int]
    rank: int = Field(description="People can only act on members with a lower rank")
    is_owner: bool
    is_online: bool

    @classmethod
    def build_member(cls, member: Member, is_online: bool) -> Self:
        return cls(
            **dict(UserSummary.build(member.user)),
            role_ids=[role.id for role in member.roles if not role.is_default],
            rank=member.rank,
            is_owner=member.user.is_superadmin,
            is_online=is_online,
        )


class StateResponse(BaseModel):
    """Everything an app shows around the messages."""

    settings: SettingsBody
    me: MemberResponse
    permissions: list[Permission]
    roles: list[RoleResponse]
    categories: list[CategoryResponse]
    rooms: list[RoomState]
    members: list[MemberResponse]


class CreateInviteRequest(BaseModel):
    valid_for_hours: int | None = Field(default=24 * 7, ge=1, le=_YEAR_IN_HOURS)
    max_uses: int | None = Field(default=None, ge=1, le=1000)


class InviteResponse(_FromModel):
    code: str
    created_by: int
    created_at: datetime
    expires_at: datetime | None
    max_uses: int | None
    uses: int


class BanRequest(BaseModel):
    reason: Description | None = None


class BannedResponse(UserSummary):
    reason: str | None

    @classmethod
    def build_banned(cls, user: User) -> Self:
        return cls(**dict(UserSummary.build(user)), reason=user.ban_reason)


class NewPasswordResponse(BaseModel):
    # Shown once: only the hash is stored.
    password: str
