"""What roles allow, and who may act on whom."""

import pytest

from kairo_core.errors import ForbiddenError
from kairo_core.modules.auth.models import User
from kairo_core.modules.guild.member import Member
from kairo_core.modules.guild.models import Role
from kairo_core.modules.guild.permissions import Permission


def _member(*roles: tuple[int, list[str]], is_owner: bool = False) -> Member:
    """Someone with these roles, each given as its position and permissions."""
    return Member(
        User(is_superadmin=is_owner),
        tuple(
            Role(id=number, position=position, permissions=permissions)
            for number, (position, permissions) in enumerate(roles)
        ),
    )


def test_roles_add_up():
    member = _member((0, ["send_messages"]), (1, ["kick_members"]))
    assert member.permissions == {Permission.SEND_MESSAGES, Permission.KICK_MEMBERS}
    member.require(Permission.KICK_MEMBERS)
    with pytest.raises(ForbiddenError):
        member.require(Permission.BAN_MEMBERS)


@pytest.mark.parametrize(
    "member", [_member((0, ["administrator"])), _member((0, []), is_owner=True)]
)
def test_administrators_and_the_owner_may_do_everything(member):
    assert member.permissions == set(Permission)


def test_the_highest_role_decides_the_rank():
    low, high = _member((0, []), (1, [])), _member((0, []), (2, []))
    high.require_outranks(low)
    for other in (high, _member((2, []))):  # themselves, and an equal
        with pytest.raises(ForbiddenError):
            high.require_outranks(other)
    _member((0, []), is_owner=True).require_outranks(high)
