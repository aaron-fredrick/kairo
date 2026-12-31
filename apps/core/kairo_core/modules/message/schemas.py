from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, ValidationError, model_validator

from kairo_core.errors import InvalidRequestError
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.schemas import UserSummary
from kairo_core.modules.media.models import Attachment
from kairo_core.modules.media.urls import download_url, thumbnail_urls
from kairo_core.modules.message.models import DirectMessage, Message

_MAX_CONTENT_LENGTH = 4000
_MAX_ATTACHMENTS = 10

Content = Annotated[str, Field(max_length=_MAX_CONTENT_LENGTH)]


class AttachmentReference(BaseModel):
    upload_id: str


class OutgoingMessage(BaseModel):
    """A message as the client sends it."""

    content: Content = ""
    # Echoed back, so the sender can match the saved message to the one already on screen.
    # Sending the same nonce again does not save the message again.
    nonce: str | None = Field(default=None, min_length=1, max_length=64)
    attachments: list[AttachmentReference] = Field(default=[], max_length=_MAX_ATTACHMENTS)

    @model_validator(mode="after")
    def _reject_empty(self) -> Self:
        if not self.content.strip() and not self.attachments:
            raise ValueError("a message needs text or an attachment")
        return self


def parse_outgoing(body: dict) -> OutgoingMessage:
    try:
        return OutgoingMessage.model_validate(body)
    except ValidationError as error:
        problems = "; ".join(problem["msg"] for problem in error.errors())
        raise InvalidRequestError(problems) from error


class EditRequest(BaseModel):
    content: Content


class ReadRequest(BaseModel):
    message_id: int = Field(ge=1, le=2**31 - 1)


class OutgoingDirectMessage(BaseModel):
    content: Content = Field(min_length=1)


class AttachmentResponse(BaseModel):
    attachment_id: int
    blob_hash: str
    filename: str
    mime_type: str
    size_bytes: int
    file_url: str
    thumbnails: dict[str, str]
    thumbnails_ready: bool

    @classmethod
    def build(cls, attachment: Attachment) -> Self:
        upload = attachment.upload
        return cls(
            attachment_id=attachment.id,
            blob_hash=upload.hash_id,
            filename=attachment.filename,
            mime_type=upload.mime_type,
            size_bytes=upload.size_bytes,
            file_url=download_url(attachment.id),
            thumbnails=thumbnail_urls(attachment.id),
            thumbnails_ready=upload.thumbnails_ready,
        )


class ReactionResponse(BaseModel):
    emoji: str
    user_ids: list[int]


@dataclass(frozen=True)
class MessageExtras:
    """What belongs to a message but is stored elsewhere."""

    attachments: list[Attachment]
    # Who reacted, by emoji.
    reactions: dict[str, list[int]]


class MessageResponse(BaseModel):
    id: int
    room_id: int
    content: str
    sender: UserSummary
    created_at: datetime
    edited_at: datetime | None
    nonce: str | None
    attachments: list[AttachmentResponse]
    reactions: list[ReactionResponse]

    @classmethod
    def build(cls, message: Message, sender: User, extras: MessageExtras) -> Self:
        return cls(
            id=message.id,
            room_id=message.room_id,
            content=message.content,
            sender=UserSummary.build(sender),
            created_at=message.created_at,
            edited_at=message.edited_at,
            nonce=message.nonce,
            attachments=[AttachmentResponse.build(attachment) for attachment in extras.attachments],
            reactions=[
                ReactionResponse(emoji=emoji, user_ids=user_ids)
                for emoji, user_ids in extras.reactions.items()
            ],
        )

    def to_event(self, name: str = "new_message") -> dict:
        return {"event": name, "message": self.model_dump(mode="json")}


class DirectMessageResponse(BaseModel):
    id: int
    content: str
    sender_id: int
    sender_username: str
    recipient_id: int
    recipient_username: str
    created_at: datetime

    @classmethod
    def build(cls, message: DirectMessage, sender: User, recipient: User) -> Self:
        return cls(
            id=message.id,
            content=message.content,
            sender_id=sender.id,
            sender_username=sender.username,
            recipient_id=recipient.id,
            recipient_username=recipient.username,
            created_at=message.created_at,
        )
