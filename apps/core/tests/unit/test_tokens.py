from datetime import timedelta

import jwt
import pytest

from kairo_core.errors import UnauthorizedError
from kairo_core.modules.auth.tokens import (
    MAX_PASSWORD_BYTES,
    AccessClaims,
    AccessTokens,
    hash_password,
    verify_password,
)

SECRET = "test-secret-that-is-long-enough-to-use"
CLAIMS = AccessClaims(user_id=7, session_id="session")


def _tokens(secret: str = SECRET, minutes: int = 5) -> AccessTokens:
    return AccessTokens(secret, timedelta(minutes=minutes))


def test_a_token_says_who_it_was_issued_to():
    assert _tokens().verify(_tokens().issue(CLAIMS)) == CLAIMS


@pytest.mark.parametrize(
    "token",
    [
        "",
        "not a token",
        _tokens(minutes=-1).issue(CLAIMS),
        _tokens(secret="another-secret-that-is-long-enough").issue(CLAIMS),
        jwt.encode({"sub": "7", "sid": "session", "type": "access"}, SECRET),  # never expires
        jwt.encode({"sub": "7", "sid": "s", "type": "other", "exp": 9_999_999_999}, SECRET),
        jwt.encode({"sub": "7", "sid": "s", "type": "access", "exp": 9_999_999_999}, None, "none"),
    ],
    ids=["empty", "garbage", "expired", "other secret", "no expiry", "other type", "unsigned"],
)
def test_other_tokens_are_refused(token):
    with pytest.raises(UnauthorizedError):
        _tokens().verify(token)


async def test_passwords():
    hashed = await hash_password("a-good-long-password")
    assert "a-good-long-password" not in hashed
    assert await verify_password("a-good-long-password", hashed)
    assert not await verify_password("a-good-long-passwords", hashed)


async def test_a_password_is_never_compared_by_its_beginning():
    longest = "x" * MAX_PASSWORD_BYTES
    assert not await verify_password(longest + "y", await hash_password(longest))
