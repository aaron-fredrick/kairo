from typing import Annotated

from fastapi import APIRouter, Query

from kairo_core.dependencies import AdminServiceDep, ContainerDep, CurrentUser, PresenceDep
from kairo_core.health import run_checks
from kairo_core.infra.database import MAX_ID
from kairo_core.modules.admin.schemas import ActivityResponse, OverviewResponse, PeopleResponse

router = APIRouter(prefix="/api/admin", tags=["Administration"])

Limit = Annotated[int, Query(ge=1, le=100)]
Id = Annotated[int | None, Query(ge=1, le=MAX_ID)]


@router.get("/overview")
async def get_overview(
    user: CurrentUser, admin: AdminServiceDep, presence: PresenceDep, container: ContainerDep
) -> OverviewResponse:
    return await admin.get_overview(user, await presence.list_users(), await run_checks(container))


@router.get("/people")
async def list_people(
    user: CurrentUser,
    admin: AdminServiceDep,
    presence: PresenceDep,
    search: Annotated[str, Query(max_length=50)] = "",
    offset: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
    limit: Limit = 50,
) -> PeopleResponse:
    """Everyone who ever had an account here, guests included; last seen first."""
    return await admin.list_people(user, await presence.list_users(), search, offset, limit)


@router.get("/activity")
async def list_activity(
    user: CurrentUser,
    admin: AdminServiceDep,
    person_id: Id = None,
    before_id: Id = None,
    limit: Limit = 50,
) -> list[ActivityResponse]:
    return await admin.list_activity(user, person_id, before_id, limit)
