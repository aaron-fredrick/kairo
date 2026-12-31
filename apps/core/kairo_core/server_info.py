from fastapi import APIRouter
from pydantic import BaseModel

from kairo_core.dependencies import GuildServiceDep, MembershipServiceDep, SettingsDep
from kairo_core.modules.guild.models import JoinPolicy

router = APIRouter(prefix="/api/server", tags=["Server"])


class ServerInfoResponse(BaseModel):
    """What an app needs to know before anyone signs in."""

    name: str
    join_policy: JoinPolicy
    allow_guests: bool
    needs_password: bool
    # Whether the invite in the request can be used; null if there was none.
    is_invite_valid: bool | None
    # Where to open live connections; null means the address this answer came from.
    realtime_url: str | None


@router.get("")
async def get_server_info(
    settings: SettingsDep,
    guild: GuildServiceDep,
    members: MembershipServiceDep,
    invite: str | None = None,
) -> ServerInfoResponse:
    server = await guild.get_settings()
    return ServerInfoResponse(
        name=server.name,
        join_policy=JoinPolicy(server.join_policy),
        allow_guests=server.allow_guests,
        needs_password=settings.server_password is not None,
        is_invite_valid=await members.is_valid_invite(invite) if invite else None,
        realtime_url=settings.realtime_url,
    )
