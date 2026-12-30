from typing import Annotated

from fastapi import APIRouter, Path, Query, status
from pydantic import AfterValidator, StringConstraints

from kairo_core.dependencies import CurrentUser, MessageServiceDep
from kairo_core.modules.message.emoji import require_emoji
from kairo_core.modules.message.schemas import (
    DirectMessageResponse,
    EditRequest,
    MessageResponse,
    OutgoingDirectMessage,
    OutgoingMessage,
    ReadRequest,
)
from kairo_core.modules.message.service import Page

room_messages_router = APIRouter(prefix="/api/rooms/{room_id}/messages", tags=["Messages"])
rooms_router = APIRouter(prefix="/api/rooms", tags=["Messages"])
search_router = APIRouter(prefix="/api/search", tags=["Messages"])
direct_messages_router = APIRouter(prefix="/api/dm", tags=["Direct messages"])

Emoji = Annotated[str, Path(max_length=32), AfterValidator(require_emoji)]
SearchText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Limit = Annotated[int, Query(ge=1, le=100)]


@room_messages_router.get("")
async def list_messages(
    room_id: int,
    user: CurrentUser,
    messages: MessageServiceDep,
    limit: Limit = 50,
    before: int | None = None,
    after: int | None = None,
) -> list[MessageResponse]:
    return await messages.list_room_messages(user, room_id, Page(limit, before, after))


@room_messages_router.post("", status_code=status.HTTP_201_CREATED)
async def send_message(
    room_id: int, outgoing: OutgoingMessage, user: CurrentUser, messages: MessageServiceDep
) -> MessageResponse:
    return (await messages.send_room_message(user, room_id, outgoing)).message


@room_messages_router.patch("/{message_id}")
async def edit_message(
    room_id: int,
    message_id: int,
    request: EditRequest,
    user: CurrentUser,
    messages: MessageServiceDep,
) -> MessageResponse:
    return await messages.edit(user, room_id, message_id, request.content)


@room_messages_router.delete("/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(
    room_id: int, message_id: int, user: CurrentUser, messages: MessageServiceDep
) -> None:
    await messages.delete(user, room_id, message_id)


@room_messages_router.put("/{message_id}/reactions/{emoji}", status_code=status.HTTP_204_NO_CONTENT)
async def add_reaction(
    room_id: int, message_id: int, emoji: Emoji, user: CurrentUser, messages: MessageServiceDep
) -> None:
    await messages.add_reaction(user, room_id, message_id, emoji)


@room_messages_router.delete(
    "/{message_id}/reactions/{emoji}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_reaction(
    room_id: int, message_id: int, emoji: Emoji, user: CurrentUser, messages: MessageServiceDep
) -> None:
    await messages.remove_reaction(user, room_id, message_id, emoji)


@rooms_router.put("/{room_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    room_id: int, request: ReadRequest, user: CurrentUser, messages: MessageServiceDep
) -> None:
    await messages.mark_read(user, room_id, request.message_id)


@search_router.get("")
async def search(
    q: SearchText,
    user: CurrentUser,
    messages: MessageServiceDep,
    room_id: int | None = None,
    before: int | None = None,
) -> list[MessageResponse]:
    return await messages.search(user, q, room_id, before)


@direct_messages_router.post("/{username}", status_code=status.HTTP_201_CREATED)
async def send_direct_message(
    username: str, outgoing: OutgoingDirectMessage, user: CurrentUser, messages: MessageServiceDep
) -> DirectMessageResponse:
    return await messages.send_direct_message(user, username, outgoing.content)


@direct_messages_router.get("/{username}")
async def list_direct_messages(
    username: str, user: CurrentUser, messages: MessageServiceDep, limit: Limit = 50
) -> list[DirectMessageResponse]:
    return await messages.list_direct_messages(user, username, limit)
