from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.tokens import MAX_PASSWORD_BYTES
from kairo_core.modules.media.urls import avatar_urls


def _fit_bcrypt(password: str) -> str:
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError(f"must be at most {MAX_PASSWORD_BYTES} bytes")
    return password


NewPassword = Annotated[str, Field(min_length=10), AfterValidator(_fit_bcrypt)]
NewUsername = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=2, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
    ),
]


class JoinRequest(BaseModel):
    password: str | None = Field(default=None, description="The server's password, if it has one")
    invite: str | None = None


class RegisterRequest(BaseModel):
    username: NewUsername
    password: NewPassword
    server_password: str | None = None
    invite: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str
    # Only needed to come back after being kicked.
    server_password: str | None = None
    invite: str | None = None


class ClaimRequest(BaseModel):
    username: NewUsername
    password: NewPassword


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: NewPassword


class RefreshRequest(BaseModel):
    refresh_token: str


class SignedInResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 - the scheme's name, not a secret
    expires_in: int = Field(description="Seconds until the access token expires")
    username: str


class UserSummary(BaseModel):
    """A person as everyone sees them."""

    id: int
    username: str
    is_guest: bool
    pfp_urls: dict[str, str] | None

    @classmethod
    def build(cls, user: User) -> Self:
        return cls(
            id=user.id,
            username=user.username,
            is_guest=user.is_anonymous,
            pfp_urls=avatar_urls(user.pfp_hash),
        )
