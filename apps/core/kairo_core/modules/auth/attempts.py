"""Slows down guessing of passwords and mass creation of accounts."""

from fastapi import Request

from kairo_core.dependencies import RateLimiterDep, SettingsDep
from kairo_core.infra.rate_limit import limit_attempts

_LOGIN_WINDOW_SECONDS = 15 * 60
_LOGINS_PER_ACCOUNT = 10
_LOGINS_PER_ADDRESS = 100
_JOIN_WINDOW_SECONDS = 60 * 60


class AttemptLimits:
    def __init__(self, request: Request, limiter: RateLimiterDep, settings: SettingsDep) -> None:
        self._address = request.client.host if request.client else "unknown"
        self._limiter = limiter
        self._joins_per_hour = settings.joins_per_hour

    async def before_login(self, username: str) -> None:
        # Per address and account, so nobody can lock someone else out from elsewhere.
        await limit_attempts(
            self._limiter,
            self._account_key(username),
            attempts=_LOGINS_PER_ACCOUNT,
            window_seconds=_LOGIN_WINDOW_SECONDS,
        )
        await limit_attempts(
            self._limiter,
            f"login:{self._address}",
            attempts=_LOGINS_PER_ADDRESS,
            window_seconds=_LOGIN_WINDOW_SECONDS,
        )

    async def after_login(self, username: str) -> None:
        await self._limiter.forget(self._account_key(username))

    async def before_join(self) -> None:
        """Also counts attempts with a wrong server password or invite."""
        if self._joins_per_hour:
            await limit_attempts(
                self._limiter,
                f"join:{self._address}",
                attempts=self._joins_per_hour,
                window_seconds=_JOIN_WINDOW_SECONDS,
            )

    def _account_key(self, username: str) -> str:
        return f"login:{self._address}:{username.lower()[:50]}"
