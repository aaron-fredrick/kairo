"""Someone's standing on the server: their roles, and what those allow."""

from dataclasses import dataclass
from functools import cached_property

from kairo_core.errors import ForbiddenError
from kairo_core.modules.auth.models import User
from kairo_core.modules.guild.models import Role
from kairo_core.modules.guild.permissions import Permission

_OWNER_RANK = 1_000_000


@dataclass(frozen=True)
class Member:
    user: User
    # Always includes the default role.
    roles: tuple[Role, ...]

    @cached_property
    def role_ids(self) -> frozenset[int]:
        return frozenset(role.id for role in self.roles)

    @cached_property
    def permissions(self) -> frozenset[Permission]:
        granted = {Permission(name) for role in self.roles for name in role.permissions}
        if self.user.is_superadmin or Permission.ADMINISTRATOR in granted:
            return frozenset(Permission)
        return frozenset(granted)

    @property
    def rank(self) -> int:
        """Nobody can act on people or roles at or above their own rank."""
        return _OWNER_RANK if self.user.is_superadmin else max(role.position for role in self.roles)

    @property
    def is_administrator(self) -> bool:
        return Permission.ADMINISTRATOR in self.permissions

    def can(self, permission: Permission) -> bool:
        return permission in self.permissions

    def require(self, permission: Permission) -> None:
        if not self.can(permission):
            raise ForbiddenError("You do not have permission to do this")

    def require_outranks(self, other: "Member") -> None:
        if self.rank <= other.rank:
            raise ForbiddenError("This person's role is as high as yours or higher")
