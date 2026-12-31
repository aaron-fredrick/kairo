from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from opentelemetry import metrics
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kairo_core.errors import ForbiddenError, InvalidRequestError, NotFoundError
from kairo_core.infra.database import MAX_ID
from kairo_core.infra.events import EventBus, room_channel
from kairo_core.modules.audit.models import Action
from kairo_core.modules.audit.service import AuditService
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.service import AuthService
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.permissions import Permission
from kairo_core.modules.guild.service import GuildService
from kairo_core.modules.media.models import Attachment
from kairo_core.modules.media.preview_queue import PreviewQueue
from kairo_core.modules.media.service import MediaService
from kairo_core.modules.media.urls import thumbnail_urls
from kairo_core.modules.message.models import DirectMessage, Message, Reaction, ReadState
from kairo_core.modules.message.schemas import (
    DirectMessageResponse,
    MessageExtras,
    MessageResponse,
    OutgoingMessage,
)

logger = structlog.get_logger(__name__)

_messages_sent = metrics.get_meter(__name__).create_counter(
    "kairo.messages.sent", unit="{message}", description="Messages saved in channels."
)

_SEARCH_RESULTS = 25
_MAX_DIFFERENT_REACTIONS = 20


@dataclass(frozen=True)
class Page:
    """A slice of history: the newest messages, or those next to a known message."""

    limit: int
    before: int | None = None
    after: int | None = None


@dataclass(frozen=True)
class SentMessage:
    message: MessageResponse
    # False if the sender had already sent it.
    is_new: bool


@dataclass(frozen=True)
class MessageCollaborators:
    auth: AuthService
    guild: GuildService
    media: MediaService
    events: EventBus
    previews: PreviewQueue
    audit: AuditService


@dataclass(frozen=True)
class RoomActivity:
    last_message_id: int | None
    last_read_id: int | None
    is_unread: bool


class MessageService:
    def __init__(self, db: AsyncSession, collaborators: MessageCollaborators) -> None:
        self._db = db
        self._auth = collaborators.auth
        self._guild = collaborators.guild
        self._media = collaborators.media
        self._events = collaborators.events
        self._previews = collaborators.previews
        self._audit = collaborators.audit

    async def announce_previews(self, attachment: Attachment) -> None:
        room_id = await self.get_room_id(attachment.message_id)
        if room_id is None:
            return  # the message was deleted meanwhile
        await self._events.publish(
            room_channel(room_id),
            {
                "event": "thumbnails_ready",
                "room_id": room_id,
                "attachment_id": attachment.id,
                "thumbnails": thumbnail_urls(attachment.id),
            },
        )

    async def list_room_messages(
        self, user: User, room_id: int, page: Page
    ) -> list[MessageResponse]:
        """Return one page of a room's history, oldest first."""
        if page.before is not None and page.after is not None:
            raise InvalidRequestError("Use either before or after, not both")
        await self._guild.require_visible_room(user, room_id)

        query = select(Message).where(Message.room_id == room_id).limit(page.limit)
        if page.after is not None:
            query = query.where(Message.id > page.after).order_by(Message.id)
        else:
            if page.before is not None:
                query = query.where(Message.id < page.before)
            query = query.order_by(Message.id.desc())
        messages = sorted(await self._db.scalars(query), key=lambda message: message.id)

        return await self._build_responses(messages)

    async def search(
        self, user: User, text: str, room_id: int | None, before: int | None
    ) -> list[MessageResponse]:
        """Return the newest messages containing the text, in channels the user may see."""
        room_ids = [room.id for room in await self._guild.list_visible_rooms(user)]
        if room_id is not None:
            await self._guild.require_visible_room(user, room_id)
            room_ids = [room_id]
        query = (
            select(Message)
            .where(Message.room_id.in_(room_ids), Message.content.icontains(text, autoescape=True))
            .order_by(Message.id.desc())
            .limit(_SEARCH_RESULTS)
        )
        if before is not None:
            query = query.where(Message.id < before)
        return await self._build_responses(list(await self._db.scalars(query)))

    async def _build_responses(self, messages: list[Message]) -> list[MessageResponse]:
        ids = [message.id for message in messages]
        senders = await self._auth.get_users(message.sender_id for message in messages)
        attachments = await self._media.list_attachments(ids)
        reactions = await self._list_reactions(ids)
        return [
            MessageResponse.build(
                message,
                senders[message.sender_id],
                MessageExtras(attachments[message.id], reactions[message.id]),
            )
            for message in messages
        ]

    async def _list_reactions(self, message_ids: list[int]) -> dict[int, dict[str, list[int]]]:
        reactions: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
        query = (
            select(Reaction)
            .where(Reaction.message_id.in_(message_ids))
            .order_by(Reaction.created_at, Reaction.user_id)
        )
        for reaction in await self._db.scalars(query):
            reactions[reaction.message_id][reaction.emoji].append(reaction.user_id)
        return reactions

    async def send_room_message(
        self, user: User, room_id: int, outgoing: OutgoingMessage
    ) -> SentMessage:
        member = await self._require_room_member(user, room_id)
        member.require(Permission.SEND_MESSAGES)
        if outgoing.attachments:
            member.require(Permission.ATTACH_FILES)
        if earlier := await self._find_sent(user, room_id, outgoing.nonce):
            # The copy of core that saved it may have stopped before it could tell anyone.
            await self._announce(earlier)
            return SentMessage(earlier, is_new=False)

        message = Message(
            content=outgoing.content, sender_id=user.id, room_id=room_id, nonce=outgoing.nonce
        )
        try:
            async with self._db.begin_nested():
                self._db.add(message)
        except IntegrityError:  # the same message arrived twice at the same moment
            if earlier := await self._find_sent(user, room_id, outgoing.nonce):
                return SentMessage(earlier, is_new=False)
            raise
        attachments = await self._media.attach(
            user, message.id, [reference.upload_id for reference in outgoing.attachments]
        )
        await self._db.refresh(message)
        response = MessageResponse.build(message, user, MessageExtras(attachments, {}))
        await self._advance_read_state(user.id, room_id, message.id)

        # Saved before anyone is told, so an announced message can always be fetched again.
        await self._db.commit()
        _messages_sent.add(1)
        await self._announce(response)
        return SentMessage(response, is_new=True)

    async def _announce(self, message: MessageResponse) -> None:
        """Tell the room, and have missing previews made. Doing it twice is harmless."""
        await self._events.publish(room_channel(message.room_id), message.to_event())
        await self._previews.enqueue(
            attachment.attachment_id
            for attachment in message.attachments
            if not attachment.thumbnails_ready
        )

    async def _find_sent(
        self, user: User, room_id: int, nonce: str | None
    ) -> MessageResponse | None:
        if nonce is None:
            return None
        message = await self._db.scalar(
            select(Message).where(Message.sender_id == user.id, Message.nonce == nonce)
        )
        if message is None:
            return None
        if message.room_id != room_id:
            raise InvalidRequestError("This nonce was used in another room")
        return (await self._build_responses([message]))[0]

    async def edit(
        self, user: User, room_id: int, message_id: int, content: str
    ) -> MessageResponse:
        member = await self._require_room_member(user, room_id)
        message = await self._require_message(room_id, message_id)
        if message.sender_id != user.id:
            raise ForbiddenError("You can only edit your own messages")
        member.require(Permission.SEND_MESSAGES)
        attachments = await self._media.list_attachments([message_id])
        if not content.strip() and not attachments[message_id]:
            raise InvalidRequestError("A message needs text or an attachment")
        message.content = content
        message.edited_at = datetime.now(UTC)
        await self._db.commit()
        (response,) = await self._build_responses([message])
        await self._events.publish(room_channel(room_id), response.to_event("message_updated"))
        return response

    async def delete(self, user: User, room_id: int, message_id: int) -> None:
        member = await self._require_room_member(user, room_id)
        message = await self._require_message(room_id, message_id)
        if message.sender_id != user.id:
            member.require(Permission.MANAGE_MESSAGES)
            logger.info("message_deleted", message_id=message_id, deleted_by=user.id)
            room = await self._guild.require_visible_room(user, room_id)
            self._audit.record(
                Action.MESSAGE_REMOVED, user.id, target_id=message.sender_id, detail=room.name
            )
        await self._db.delete(message)
        await self._db.commit()
        await self._events.publish(
            room_channel(room_id),
            {"event": "message_deleted", "room_id": room_id, "message_id": message_id},
        )

    async def add_reaction(self, user: User, room_id: int, message_id: int, emoji: str) -> None:
        member = await self._require_room_member(user, room_id)
        member.require(Permission.ADD_REACTIONS)
        await self._require_message(room_id, message_id)
        existing = (await self._list_reactions([message_id]))[message_id]
        if user.id in existing.get(emoji, []):
            return
        if emoji not in existing and len(existing) >= _MAX_DIFFERENT_REACTIONS:
            raise InvalidRequestError("This message has too many different reactions")
        try:
            self._db.add(Reaction(message_id=message_id, user_id=user.id, emoji=emoji))
            await self._db.commit()
        except IntegrityError:
            await self._db.rollback()  # the same reaction arrived twice at the same moment
            return
        await self._announce_reaction(user, room_id, message_id, emoji, is_added=True)

    async def remove_reaction(self, user: User, room_id: int, message_id: int, emoji: str) -> None:
        await self._require_room_member(user, room_id)
        await self._require_message(room_id, message_id)
        reaction = await self._db.get(Reaction, (message_id, emoji, user.id))
        if reaction is None:
            return
        await self._db.delete(reaction)
        await self._db.commit()
        await self._announce_reaction(user, room_id, message_id, emoji, is_added=False)

    async def _announce_reaction(
        self, user: User, room_id: int, message_id: int, emoji: str, *, is_added: bool
    ) -> None:
        await self._events.publish(
            room_channel(room_id),
            {
                "event": "reaction_changed",
                "room_id": room_id,
                "message_id": message_id,
                "emoji": emoji,
                "user_id": user.id,
                "is_added": is_added,
            },
        )

    async def mark_read(self, user: User, room_id: int, message_id: int) -> None:
        await self._guild.require_visible_room(user, room_id)
        # A client may name any number, and one from the future would hide later messages.
        last_read = await self._db.scalar(
            select(func.max(Message.id)).where(Message.room_id == room_id, Message.id <= message_id)
        )
        if last_read is None:
            return
        await self._advance_read_state(user.id, room_id, last_read)
        await self._db.commit()

    async def get_activity(self, user: User, room_ids: list[int]) -> dict[int, RoomActivity]:
        """Return the newest message in each channel, and whether the user has read it."""
        newest = (
            select(func.max(Message.id))
            .where(Message.room_id.in_(room_ids))
            .group_by(Message.room_id)
        )
        messages = {
            message.room_id: message
            for message in await self._db.scalars(select(Message).where(Message.id.in_(newest)))
        }
        states = await self._db.scalars(select(ReadState).where(ReadState.user_id == user.id))
        last_read = {state.room_id: state.last_read_id for state in states}
        return {
            room_id: _describe_activity(user, messages.get(room_id), last_read.get(room_id))
            for room_id in room_ids
        }

    async def _advance_read_state(self, user_id: int, room_id: int, message_id: int) -> None:
        """Never goes back, so a second device that is behind changes nothing."""
        try:
            async with self._db.begin_nested():
                if await self._db.get(ReadState, (user_id, room_id)) is None:
                    self._db.add(
                        ReadState(user_id=user_id, room_id=room_id, last_read_id=message_id)
                    )
        except IntegrityError:
            pass  # another request created it at the same moment
        await self._db.execute(
            update(ReadState)
            .where(
                ReadState.user_id == user_id,
                ReadState.room_id == room_id,
                ReadState.last_read_id < message_id,
            )
            .values(last_read_id=message_id)
        )

    async def _require_room_member(self, user: User, room_id: int) -> Member:
        await self._guild.require_visible_room(user, room_id)
        return await self._guild.get_member(user)

    async def _require_message(self, room_id: int, message_id: int) -> Message:
        message = await self._db.get(Message, message_id) if 0 < message_id <= MAX_ID else None
        if message is None or message.room_id != room_id:
            raise NotFoundError("Message not found")
        return message

    async def require_visible_attachment(self, user: User, attachment_id: int) -> Attachment:
        """Return the attachment if the user may see the room it was posted in."""
        attachment = await self._media.get_attachment(attachment_id)
        message = await self._db.get(Message, attachment.message_id) if attachment else None
        if attachment is None or message is None:
            raise NotFoundError("File not found")
        try:
            await self._guild.require_visible_room(user, message.room_id)
        except NotFoundError as error:
            raise NotFoundError("File not found") from error
        return attachment

    async def count(self, since: datetime | None = None) -> int:
        query = select(func.count()).select_from(Message)
        if since is not None:
            query = query.where(Message.created_at >= since)
        return await self._db.scalar(query) or 0

    async def count_by_sender(self, user_ids: list[int]) -> dict[int, int]:
        rows = await self._db.execute(
            select(Message.sender_id, func.count())
            .where(Message.sender_id.in_(user_ids))
            .group_by(Message.sender_id)
        )
        return {sender_id: count for sender_id, count in rows}

    async def get_room_id(self, message_id: int) -> int | None:
        return await self._db.scalar(select(Message.room_id).where(Message.id == message_id))

    async def send_direct_message(
        self, sender: User, recipient_username: str, content: str
    ) -> DirectMessageResponse:
        recipient = await self._require_user(recipient_username)
        recipient_member, sender_member = await self._guild.get_members([recipient, sender])
        if recipient_member.is_administrator and sender_member.rank == 0:
            raise ForbiddenError("Only people with a role can message administrators directly")
        message = DirectMessage(content=content, sender_id=sender.id, recipient_id=recipient.id)
        self._db.add(message)
        await self._db.flush()
        await self._db.refresh(message)
        await self._db.commit()
        return DirectMessageResponse.build(message, sender, recipient)

    async def list_direct_messages(
        self, user: User, other_username: str, limit: int
    ) -> list[DirectMessageResponse]:
        """Return the newest messages between two people, oldest first."""
        other = await self._require_user(other_username)
        query = (
            select(DirectMessage)
            .where(
                or_(
                    and_(
                        DirectMessage.sender_id == user.id, DirectMessage.recipient_id == other.id
                    ),
                    and_(
                        DirectMessage.sender_id == other.id, DirectMessage.recipient_id == user.id
                    ),
                )
            )
            .order_by(DirectMessage.id.desc())
            .limit(limit)
        )
        people = {user.id: user, other.id: other}
        return [
            DirectMessageResponse.build(
                message, people[message.sender_id], people[message.recipient_id]
            )
            for message in reversed(list(await self._db.scalars(query)))
        ]

    async def _require_user(self, username: str) -> User:
        user = await self._auth.find_by_username(username)
        if user is None:
            raise NotFoundError("User not found")
        return user


def _describe_activity(
    user: User, newest: Message | None, last_read_id: int | None
) -> RoomActivity:
    if newest is None:
        return RoomActivity(None, last_read_id, is_unread=False)
    # What was written before someone joined does not count as unread.
    is_unread = (
        newest.created_at >= user.created_at if last_read_id is None else newest.id > last_read_id
    )
    return RoomActivity(newest.id, last_read_id, is_unread)
