from datetime import timedelta

from fastapi import APIRouter, status

from kairo_core.dependencies import (
    AuthServiceDep,
    CurrentUser,
    GuildServiceDep,
    MembershipServiceDep,
    MessageServiceDep,
    PresenceDep,
    RoleServiceDep,
)
from kairo_core.modules.guild.schemas import (
    BannedResponse,
    BanRequest,
    CategoryRequest,
    CategoryResponse,
    CreateInviteRequest,
    InviteResponse,
    LayoutRequest,
    MemberResponse,
    MemberRolesRequest,
    NewPasswordResponse,
    RoleOrderRequest,
    RoleRequest,
    RoleResponse,
    RoomRequest,
    RoomResponse,
    RoomState,
    SettingsBody,
    StateResponse,
)
from kairo_core.modules.guild.service import CategoryLayout

router = APIRouter(prefix="/api", tags=["Server"])

_NO_CONTENT = status.HTTP_204_NO_CONTENT


@router.get("/state")
async def get_state(
    user: CurrentUser,
    auth: AuthServiceDep,
    guild: GuildServiceDep,
    messages: MessageServiceDep,
    presence: PresenceDep,
) -> StateResponse:
    online = await presence.list_users()
    people = {person.id: person for person in await auth.list_registered()}
    # Guests come and go, so only those who are here now count as members.
    people |= await auth.get_users(online | {user.id})
    members = await guild.get_members(sorted(people.values(), key=lambda person: person.username))
    me = next(member for member in members if member.user.id == user.id)

    rooms = await guild.list_visible_rooms(user)
    room_roles = await guild.list_room_roles()
    activity = await messages.get_activity(user, [room.id for room in rooms])
    return StateResponse(
        settings=SettingsBody.model_validate(await guild.get_settings()),
        me=MemberResponse.build_member(me, is_online=True),
        permissions=sorted(me.permissions),
        roles=[RoleResponse.model_validate(role) for role in await guild.list_roles()],
        categories=[
            CategoryResponse.model_validate(category) for category in await guild.list_categories()
        ],
        rooms=[
            RoomState(
                **dict(RoomResponse.model_validate(room)),
                role_ids=sorted(room_roles[room.id]),
                last_message_id=activity[room.id].last_message_id,
                last_read_id=activity[room.id].last_read_id,
                is_unread=activity[room.id].is_unread,
            )
            for room in rooms
        ],
        members=[
            MemberResponse.build_member(member, is_online=member.user.id in online)
            for member in members
        ],
    )


@router.put("/settings")
async def update_settings(
    request: SettingsBody, user: CurrentUser, guild: GuildServiceDep
) -> SettingsBody:
    settings = await guild.update_settings(
        user, request.name, request.join_policy, request.allow_guests
    )
    return SettingsBody.model_validate(settings)


# -- Channels ------------------------------------------------------------------------------------


@router.get("/rooms")
async def list_rooms(user: CurrentUser, guild: GuildServiceDep) -> list[RoomResponse]:
    return [RoomResponse.model_validate(room) for room in await guild.list_visible_rooms(user)]


@router.post("/rooms", status_code=status.HTTP_201_CREATED)
async def create_room(
    request: RoomRequest, user: CurrentUser, guild: GuildServiceDep
) -> RoomResponse:
    return RoomResponse.model_validate(await guild.create_room(user, request.to_details()))


@router.put("/rooms/{room_id}")
async def update_room(
    room_id: int, request: RoomRequest, user: CurrentUser, guild: GuildServiceDep
) -> RoomResponse:
    room = await guild.update_room(user, room_id, request.to_details())
    return RoomResponse.model_validate(room)


@router.delete("/rooms/{room_id}", status_code=_NO_CONTENT)
async def delete_room(room_id: int, user: CurrentUser, guild: GuildServiceDep) -> None:
    await guild.delete_room(user, room_id)


@router.put("/layout", status_code=_NO_CONTENT)
async def arrange_channels(
    request: LayoutRequest, user: CurrentUser, guild: GuildServiceDep
) -> None:
    layout = [CategoryLayout(group.category_id, group.room_ids) for group in request.layout]
    await guild.arrange(user, layout)


@router.post("/categories", status_code=status.HTTP_201_CREATED)
async def create_category(
    request: CategoryRequest, user: CurrentUser, guild: GuildServiceDep
) -> CategoryResponse:
    return CategoryResponse.model_validate(await guild.create_category(user, request.name))


@router.put("/categories/{category_id}")
async def rename_category(
    category_id: int, request: CategoryRequest, user: CurrentUser, guild: GuildServiceDep
) -> CategoryResponse:
    category = await guild.rename_category(user, category_id, request.name)
    return CategoryResponse.model_validate(category)


@router.delete("/categories/{category_id}", status_code=_NO_CONTENT)
async def delete_category(category_id: int, user: CurrentUser, guild: GuildServiceDep) -> None:
    await guild.delete_category(user, category_id)


# -- Roles ---------------------------------------------------------------------------------------


@router.post("/roles", status_code=status.HTTP_201_CREATED)
async def create_role(
    request: RoleRequest, user: CurrentUser, roles: RoleServiceDep
) -> RoleResponse:
    return RoleResponse.model_validate(await roles.create(user, request.to_details()))


@router.put("/roles/order", status_code=_NO_CONTENT)
async def arrange_roles(
    request: RoleOrderRequest, user: CurrentUser, roles: RoleServiceDep
) -> None:
    await roles.arrange(user, request.role_ids)


@router.put("/roles/{role_id}")
async def update_role(
    role_id: int, request: RoleRequest, user: CurrentUser, roles: RoleServiceDep
) -> RoleResponse:
    return RoleResponse.model_validate(await roles.update(user, role_id, request.to_details()))


@router.delete("/roles/{role_id}", status_code=_NO_CONTENT)
async def delete_role(role_id: int, user: CurrentUser, roles: RoleServiceDep) -> None:
    await roles.delete(user, role_id)


# -- Members -------------------------------------------------------------------------------------


@router.put("/members/{member_id}/roles", status_code=_NO_CONTENT)
async def set_member_roles(
    member_id: int, request: MemberRolesRequest, user: CurrentUser, roles: RoleServiceDep
) -> None:
    await roles.set_member_roles(user, member_id, request.role_ids)


@router.post("/members/{member_id}/kick", status_code=_NO_CONTENT)
async def kick(member_id: int, user: CurrentUser, members: MembershipServiceDep) -> None:
    await members.kick(user, member_id)


@router.post("/members/{member_id}/password-reset")
async def reset_password(
    member_id: int, user: CurrentUser, members: MembershipServiceDep
) -> NewPasswordResponse:
    return NewPasswordResponse(password=await members.reset_password(user, member_id))


@router.get("/bans")
async def list_banned(user: CurrentUser, members: MembershipServiceDep) -> list[BannedResponse]:
    return [BannedResponse.build_banned(person) for person in await members.list_banned(user)]


@router.put("/bans/{member_id}", status_code=_NO_CONTENT)
async def ban(
    member_id: int, request: BanRequest, user: CurrentUser, members: MembershipServiceDep
) -> None:
    await members.ban(user, member_id, request.reason)


@router.delete("/bans/{member_id}", status_code=_NO_CONTENT)
async def unban(member_id: int, user: CurrentUser, members: MembershipServiceDep) -> None:
    await members.unban(user, member_id)


# -- Invites -------------------------------------------------------------------------------------


@router.post("/invites", status_code=status.HTTP_201_CREATED)
async def create_invite(
    request: CreateInviteRequest, user: CurrentUser, members: MembershipServiceDep
) -> InviteResponse:
    valid_for = timedelta(hours=request.valid_for_hours) if request.valid_for_hours else None
    invite = await members.create_invite(user, valid_for, request.max_uses)
    return InviteResponse.model_validate(invite)


@router.get("/invites")
async def list_invites(user: CurrentUser, members: MembershipServiceDep) -> list[InviteResponse]:
    return [InviteResponse.model_validate(invite) for invite in await members.list_invites(user)]


@router.delete("/invites/{code}", status_code=_NO_CONTENT)
async def delete_invite(code: str, user: CurrentUser, members: MembershipServiceDep) -> None:
    await members.delete_invite(user, code)
