import pytest

from kairo_core.errors import TooManyRequestsError
from kairo_core.infra import rate_limit
from kairo_core.infra.rate_limit import LocalRateLimiter, limit_attempts


@pytest.fixture
def clock(monkeypatch) -> list[float]:
    """The current time, as a list so that tests can change it."""
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    return now


async def _try(limiter: LocalRateLimiter, key: str = "mia") -> None:
    await limit_attempts(limiter, key, attempts=2, window_seconds=60)


async def test_attempts_are_limited_until_the_window_ends(clock):
    limiter = LocalRateLimiter()
    await _try(limiter)
    await _try(limiter)
    with pytest.raises(TooManyRequestsError):
        await _try(limiter)
    await _try(limiter, "max")

    clock[0] += 59
    with pytest.raises(TooManyRequestsError):
        await _try(limiter)
    clock[0] += 1
    await _try(limiter)


async def test_forgetting_starts_again(clock):
    limiter = LocalRateLimiter()
    for _ in range(3):
        await _try(limiter)
        await _try(limiter)
        await limiter.forget("mia")
