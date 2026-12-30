"""What the gateway asks core. Present only when INTERNAL_SECRET is set."""

import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel

from kairo_core.dependencies import AuthServiceDep, GuildServiceDep, MessageServiceDep, SettingsDep
from kairo_core.errors import ForbiddenError
from kairo_core.modules.auth.schemas import UserSummary
from kairo_core.modules.message.schemas import parse_outgoing


def _require_gateway(
    settings: SettingsDep, x_internal_secret: Annotated[str, Header()] = ""
) -> None:
    expected = settings.internal_secret
    if expected is None or not secrets.compare_digest(
        x_internal_secret.encode(), expected.get_secret_value().encode()
    ):
        raise ForbiddenError("Access denied")


router = APIRouter(
    prefix="/internal", dependencies=[Depends(_require_gateway)], include_in_schema=False
)


class AuthorizeRequest(BaseModel):
    token: str


class VisibleRoomsResponse(BaseModel):
    room_ids: list[int]


class AuthorizeResponse(VisibleRoomsResponse):
    session_id: str
    user: UserSummary


class SessionReference(BaseModel):
    """An open connection's session. Its access token has usually expired by now."""

    session_id: str
    user_id: int


class SendRequest(SessionReference):
    room_id: int
    message: dict[str, Any]


class SendResponse(BaseModel):
    # Set if the message had been sent before: then only its sender still needs to hear of it.
    earlier_event: dict[str, Any] | None


@router.post("/authorize")
async def authorize(
    request: AuthorizeRequest, auth: AuthServiceDep, guild: GuildServiceDep
) -> AuthorizeResponse:
    user, session_id = await auth.authenticate(request.token)
    rooms = await guild.list_visible_rooms(user)
    return AuthorizeResponse(
        session_id=session_id, user=UserSummary.build(user), room_ids=[room.id for room in rooms]
    )


@router.post("/recheck")
async def recheck(
    session: SessionReference, auth: AuthServiceDep, guild: GuildServiceDep
) -> VisibleRoomsResponse:
    user = await auth.require_session(session.session_id, session.user_id)
    rooms = await guild.list_visible_rooms(user)
    return VisibleRoomsResponse(room_ids=[room.id for room in rooms])


@router.post("/messages")
async def send_message(
    request: SendRequest, auth: AuthServiceDep, messages: MessageServiceDep
) -> SendResponse:
    user = await auth.require_session(request.session_id, request.user_id)
    sent = await messages.send_room_message(user, request.room_id, parse_outgoing(request.message))
    return SendResponse(earlier_event=None if sent.is_new else sent.message.to_event())
