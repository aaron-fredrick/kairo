"""Passwords and tokens."""

import asyncio
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from kairo_core.errors import UnauthorizedError

_ALGORITHM = "HS256"
_ACCESS_TYPE = "access"

# bcrypt ignores or rejects anything longer.
MAX_PASSWORD_BYTES = 72


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    session_id: str


class AccessTokens:
    def __init__(self, secret: str, lifetime: timedelta) -> None:
        self._secret = secret
        self._lifetime = lifetime

    def issue(self, claims: AccessClaims) -> str:
        payload = {
            "sub": str(claims.user_id),
            "sid": claims.session_id,
            "type": _ACCESS_TYPE,
            "exp": datetime.now(UTC) + self._lifetime,
        }
        return jwt.encode(payload, self._secret, algorithm=_ALGORITHM)

    def verify(self, token: str) -> AccessClaims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[_ALGORITHM],
                options={"require": ["sub", "sid", "type", "exp"]},
            )
            if payload["type"] != _ACCESS_TYPE:
                raise UnauthorizedError("Invalid access token")
            return AccessClaims(user_id=int(payload["sub"]), session_id=str(payload["sid"]))
        except (jwt.InvalidTokenError, ValueError) as error:
            raise UnauthorizedError("Invalid or expired access token") from error


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    # The token is already random, so a fast hash is enough to protect a leaked database.
    return hashlib.sha256(token.encode()).hexdigest()


async def hash_password(password: str) -> str:
    hashed = await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())
    return hashed.decode()


async def verify_password(password: str, hashed: str) -> bool:
    encoded = password.encode()
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    return await asyncio.to_thread(bcrypt.checkpw, encoded, hashed.encode())
