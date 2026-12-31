import asyncio
from collections.abc import Awaitable

import structlog
from fastapi import APIRouter, Response, status

from kairo_core.container import Container
from kairo_core.dependencies import ContainerDep
from kairo_core.infra.storage_identity import require_storage

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])

_CHECK_TIMEOUT_SECONDS = 3


@router.get("/live")
async def is_alive() -> dict[str, str]:
    """Whether the process runs. Says nothing about the services it depends on."""
    return {"status": "ok"}


@router.get("/ready")
async def is_ready(container: ContainerDep, response: Response) -> dict[str, object]:
    """Whether core can serve requests; load balancers should use this one."""
    checks = await run_checks(container)
    is_healthy = all(checks.values())
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if is_healthy else "unavailable",
        "checks": {name: "ok" if passed else "failed" for name, passed in checks.items()},
    }


async def run_checks(container: Container) -> dict[str, bool]:
    """Ask everything core depends on whether it works."""
    checks: dict[str, Awaitable[object]] = {
        "database": container.database.ping(),
        # Also notices when a shared folder is no longer mounted.
        "storage": require_storage(container.storage, container.storage_id),
    }
    if container.redis:
        checks["redis"] = container.redis.ping()
    results = await asyncio.gather(*(_check(name, check) for name, check in checks.items()))
    return dict(zip(checks, results, strict=True))


async def _check(name: str, check: Awaitable[object]) -> bool:
    try:
        await asyncio.wait_for(check, _CHECK_TIMEOUT_SECONDS)
    except Exception:
        # Any failure means "not ready"; the reason goes to the log, not to the caller.
        logger.warning("health_check_failed", check=name, exc_info=True)
        return False
    return True
