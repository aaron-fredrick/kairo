"""What route handlers can ask FastAPI for."""

import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.requests import HTTPConnection

from kairo_core.config import Settings
from kairo_core.container import Container, Services
from kairo_core.errors import ForbiddenError, UnauthorizedError
from kairo_core.infra.events import EventBus
from kairo_core.infra.rate_limit import RateLimiter
from kairo_core.modules.admin.service import AdminService
from kairo_core.modules.auth.models import User
from kairo_core.modules.auth.service import AuthService
from kairo_core.modules.guild.membership import MembershipService
from kairo_core.modules.guild.roles import RoleService
from kairo_core.modules.guild.service import GuildService
from kairo_core.modules.media.service import MediaService
from kairo_core.modules.message.service import MessageService
from kairo_core.modules.realtime.presence import Presence

_TOKEN_COOKIE = "kairo_token"  # noqa: S105 - the cookie's name, not a secret


def get_container(connection: HTTPConnection) -> Container:
    return connection.app.state.container


ContainerDep = Annotated[Container, Depends(get_container)]


async def _get_services(container: ContainerDep) -> AsyncIterator[Services]:
    async with container.open_services() as services:
        yield services


_ServicesDep = Annotated[Services, Depends(_get_services)]


def _read_access_token(request: Request) -> str:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token
    # Images load without headers, so reads may use the cookie. Writes may not:
    # the browser sends cookies for other sites' requests too.
    if request.method == "GET" and (token := request.cookies.get(_TOKEN_COOKIE)):
        return token
    raise UnauthorizedError("Not authenticated")


async def _authenticate(request: Request, services: _ServicesDep) -> tuple[User, str]:
    return await services.auth.authenticate(_read_access_token(request))


_AuthenticatedDep = Annotated[tuple[User, str], Depends(_authenticate)]


def _get_settings(container: ContainerDep) -> Settings:
    return container.settings


def _get_events(container: ContainerDep) -> EventBus:
    return container.events


def _get_rate_limiter(container: ContainerDep) -> RateLimiter:
    return container.rate_limiter


def _get_presence(container: ContainerDep) -> Presence:
    return container.presence


def _get_auth(services: _ServicesDep) -> AuthService:
    return services.auth


def _get_guild(services: _ServicesDep) -> GuildService:
    return services.guild


def _get_roles(services: _ServicesDep) -> RoleService:
    return services.roles


def _get_members(services: _ServicesDep) -> MembershipService:
    return services.members


def _get_media(services: _ServicesDep) -> MediaService:
    return services.media


def _get_messages(services: _ServicesDep) -> MessageService:
    return services.messages


def _get_admin(services: _ServicesDep) -> AdminService:
    return services.admin


def _get_user(authenticated: _AuthenticatedDep) -> User:
    return authenticated[0]


def _get_session_id(authenticated: _AuthenticatedDep) -> str:
    return authenticated[1]


SettingsDep = Annotated[Settings, Depends(_get_settings)]
EventBusDep = Annotated[EventBus, Depends(_get_events)]
RateLimiterDep = Annotated[RateLimiter, Depends(_get_rate_limiter)]
PresenceDep = Annotated[Presence, Depends(_get_presence)]
AuthServiceDep = Annotated[AuthService, Depends(_get_auth)]
GuildServiceDep = Annotated[GuildService, Depends(_get_guild)]
RoleServiceDep = Annotated[RoleService, Depends(_get_roles)]
MembershipServiceDep = Annotated[MembershipService, Depends(_get_members)]
MediaServiceDep = Annotated[MediaService, Depends(_get_media)]
MessageServiceDep = Annotated[MessageService, Depends(_get_messages)]
AdminServiceDep = Annotated[AdminService, Depends(_get_admin)]
CurrentUser = Annotated[User, Depends(_get_user)]
CurrentSessionId = Annotated[str, Depends(_get_session_id)]


def require_internal_secret(
    settings: SettingsDep, x_internal_secret: Annotated[str, Header()] = ""
) -> None:
    """Let only Kairo's own services pass."""
    expected = settings.internal_secret
    if expected is None or not secrets.compare_digest(
        x_internal_secret.encode(), expected.get_secret_value().encode()
    ):
        raise ForbiddenError("Access denied")
