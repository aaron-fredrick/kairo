from typing import Annotated

from fastapi import APIRouter, Depends, status

from kairo_core.dependencies import (
    AuthServiceDep,
    CurrentSessionId,
    CurrentUser,
    EventBusDep,
    MembershipServiceDep,
)
from kairo_core.infra.events import publish_server_changed
from kairo_core.modules.auth.attempts import AttemptLimits
from kairo_core.modules.auth.schemas import (
    ChangePasswordRequest,
    ClaimRequest,
    JoinRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    SignedInResponse,
    UserSummary,
)
from kairo_core.modules.auth.service import SignedIn
from kairo_core.modules.guild.membership import Admission

auth_router = APIRouter(prefix="/auth", tags=["Auth"])
users_router = APIRouter(prefix="/api/users", tags=["Users"])

LimitsDep = Annotated[AttemptLimits, Depends()]


def _to_response(signed_in: SignedIn) -> SignedInResponse:
    return SignedInResponse(
        access_token=signed_in.access_token,
        refresh_token=signed_in.refresh_token,
        expires_in=signed_in.expires_in,
        username=signed_in.user.username,
    )


@auth_router.post("/join")
async def join_as_guest(
    request: JoinRequest, members: MembershipServiceDep, limits: LimitsDep
) -> SignedInResponse:
    await limits.before_join()
    return _to_response(await members.join_as_guest(Admission(request.password, request.invite)))


@auth_router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    request: RegisterRequest, members: MembershipServiceDep, limits: LimitsDep
) -> SignedInResponse:
    await limits.before_join()
    admission = Admission(request.server_password, request.invite)
    return _to_response(await members.register(request.username, request.password, admission))


@auth_router.post("/login")
async def login(
    request: LoginRequest, members: MembershipServiceDep, limits: LimitsDep
) -> SignedInResponse:
    await limits.before_login(request.username)
    admission = Admission(request.server_password, request.invite)
    signed_in = await members.login(request.username, request.password, admission)
    await limits.after_login(request.username)
    return _to_response(signed_in)


@auth_router.post("/refresh")
async def refresh(request: RefreshRequest, auth: AuthServiceDep) -> SignedInResponse:
    return _to_response(await auth.refresh(request.refresh_token))


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    user: CurrentUser, session_id: CurrentSessionId, auth: AuthServiceDep, events: EventBusDep
) -> None:
    await auth.logout(user, session_id)
    await publish_server_changed(events, user_id=user.id)


@users_router.get("/me")
async def get_profile(user: CurrentUser) -> UserSummary:
    return UserSummary.build(user)


@users_router.post("/me/claim")
async def claim_account(
    request: ClaimRequest, user: CurrentUser, auth: AuthServiceDep, events: EventBusDep
) -> UserSummary:
    """Turn a guest into a registered account."""
    await auth.claim_account(user, request.username, request.password)
    await publish_server_changed(events)
    return UserSummary.build(user)


@users_router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    request: ChangePasswordRequest,
    user: CurrentUser,
    session_id: CurrentSessionId,
    auth: AuthServiceDep,
    events: EventBusDep,
    limits: LimitsDep,
) -> None:
    await limits.before_login(user.username)
    await auth.check_current_password(user, request.current_password)
    await limits.after_login(user.username)
    await auth.change_password(user, session_id, request.new_password)
    await publish_server_changed(events, user_id=user.id)
