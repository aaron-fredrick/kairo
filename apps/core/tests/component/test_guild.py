"""Channels, roles, invites and removing people."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.component.conftest import ADMIN_PASSWORD, PASSWORD, give_role, join, login, register

SETTINGS = {"name": "Friends", "join_policy": "invite_only", "allow_guests": False}


def _state(person) -> dict:
    return person.get("/api/state").json()


def _role_ids(person) -> dict[str, int]:
    return {role["name"]: role["id"] for role in _state(person)["roles"]}


def _create_role(admin, name: str, *permissions: str) -> int:
    body = {"name": name, "permissions": permissions}
    response = admin.post("/api/roles", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


# -- State and channels --------------------------------------------------------------------------


def test_the_state_contains_what_the_app_shows(admin, member, guest):
    state = _state(member)
    assert state["settings"]["name"] == "Kairo"
    assert [role["name"] for role in state["roles"]] == ["Admin", "Moderator", "Everyone"]
    assert state["permissions"] == ["add_reactions", "attach_files", "send_messages"]
    assert [room["name"] for room in state["rooms"]] == ["public"]
    people = {person["username"]: person for person in state["members"]}
    assert set(people) == {"admin", "mia"}, "guests are listed only while connected"
    assert people["admin"]["is_owner"]
    assert guest.username in {person["username"] for person in _state(guest)["members"]}


def test_only_channel_managers_change_channels(member, moderator):
    assert member.post("/api/rooms", json={"name": "x"}).status_code == 403
    assert member.put("/api/rooms/1", json={"name": "x"}).status_code == 403
    assert member.delete("/api/rooms/1").status_code == 403
    assert member.post("/api/categories", json={"name": "x"}).status_code == 403
    assert member.put("/api/layout", json={"layout": []}).status_code == 403
    created = moderator.post("/api/rooms", json={"name": "games"})
    assert created.status_code == 201
    assert moderator.post("/api/rooms", json={"name": "games"}).status_code == 409


def test_a_channel_can_be_changed_and_deleted(admin, member):
    member.send(1, "soon gone")
    assert admin.put("/api/rooms/1", json={"name": "lobby"}).json()["name"] == "lobby"
    assert admin.delete("/api/rooms/1").status_code == 204
    assert member.get("/api/rooms/1/messages").status_code == 404


def test_deleted_channels_stay_deleted_after_a_restart(client, admin, start):
    for room in admin.get("/api/rooms").json():
        admin.delete(f"/api/rooms/{room['id']}")
    assert login(start(), "admin", ADMIN_PASSWORD).get("/api/rooms").json() == []


def test_private_channels_open_to_chosen_roles(admin, member, moderator):
    gamers = _create_role(admin, "Gamers")
    body = {"name": "raid", "is_private": True, "role_ids": [gamers]}
    room_id = admin.post("/api/rooms", json=body).json()["id"]
    path = f"/api/rooms/{room_id}/messages"
    assert member.get(path).status_code == moderator.get(path).status_code == 404
    give_role(admin, member, "Gamers")
    assert member.get(path).status_code == 200


def test_a_moderator_cannot_lose_a_channel_by_hiding_it(moderator, rooms):
    body = {"name": "public", "is_private": True, "role_ids": []}
    assert moderator.put(f"/api/rooms/{rooms['public']}", json=body).status_code == 400
    assert moderator.put(f"/api/rooms/{rooms['admins']}", json=body).status_code == 404


def test_channels_are_arranged_in_categories(admin, rooms):
    category = admin.post("/api/categories", json={"name": "Staff"}).json()["id"]
    layout = [
        {"category_id": None, "room_ids": [rooms["public"]]},
        {"category_id": category, "room_ids": [rooms["admins"], rooms["moderators"]]},
    ]
    assert admin.put("/api/layout", json={"layout": layout}).status_code == 204
    listed = [(room["name"], room["category_id"]) for room in _state(admin)["rooms"]]
    assert listed == [("public", None), ("admins", category), ("moderators", category)]

    renamed = admin.put(f"/api/categories/{category}", json={"name": "Team"})
    assert renamed.json()["name"] == "Team"
    assert admin.delete(f"/api/categories/{category}").status_code == 204
    assert {room["category_id"] for room in _state(admin)["rooms"]} == {None}


# -- Roles ---------------------------------------------------------------------------------------


def test_permissions_follow_roles(admin, member):
    assert member.post("/api/invites", json={}).status_code == 403
    _create_role(admin, "Host", "create_invites")
    give_role(admin, member, "Host")
    assert member.post("/api/invites", json={}).status_code == 201
    give_role(admin, member)
    assert member.post("/api/invites", json={}).status_code == 403


def test_nobody_can_raise_themselves(admin, member):
    _create_role(admin, "Helper", "manage_roles", "send_messages")
    give_role(admin, member, "Helper")
    roles = _role_ids(admin)
    mine = f"/api/members/{member.id}/roles"

    assert member.put(mine, json={"role_ids": [roles["Admin"]]}).status_code == 403
    assert member.put(mine, json={"role_ids": []}).status_code == 403, "their own rank"
    body = {"name": "Helper", "permissions": ["administrator"]}
    assert member.put(f"/api/roles/{roles['Helper']}", json=body).status_code == 403
    assert member.post("/api/roles", json=body).status_code == 403
    body = {"name": "Everyone", "permissions": ["send_messages", "ban_members"]}
    assert member.put(f"/api/roles/{roles['Everyone']}", json=body).status_code == 403
    order = [roles["Helper"], roles["Admin"], roles["Moderator"]]
    assert member.put("/api/roles/order", json={"role_ids": order}).status_code == 403


def test_role_managers_manage_the_roles_below_them(admin, member, other_guest, client):
    _create_role(admin, "Helper", "manage_roles", "send_messages")
    give_role(admin, member, "Helper")
    # New roles start at the bottom, so the creator's own role stays above.
    greeter = _create_role(member, "Greeter", "send_messages")
    friend = register(client, "fred")
    path = f"/api/members/{friend.id}/roles"
    assert member.put(path, json={"role_ids": [greeter]}).status_code == 204
    assert member.delete(f"/api/roles/{greeter}").status_code == 204
    path = f"/api/members/{other_guest.id}/roles"
    assert member.put(path, json={"role_ids": []}).status_code == 400, "guests have no roles"


def test_roles_can_be_reordered(admin):
    roles = _role_ids(admin)
    order = [roles["Moderator"], roles["Admin"]]
    assert admin.put("/api/roles/order", json={"role_ids": order}).status_code == 204
    names = [role["name"] for role in _state(admin)["roles"]]
    assert names == ["Moderator", "Admin", "Everyone"]
    assert admin.put("/api/roles/order", json={"role_ids": order[:1]}).status_code == 400


def test_the_default_role_stays(admin):
    assert admin.delete(f"/api/roles/{_role_ids(admin)['Everyone']}").status_code == 400


# -- Joining -------------------------------------------------------------------------------------


def test_an_invite_only_server(client, admin, member):
    assert member.put("/api/settings", json=SETTINGS).status_code == 403
    assert admin.put("/api/settings", json=SETTINGS).json() == SETTINGS
    invite = admin.post("/api/invites", json={"max_uses": 1}).json()["code"]

    info = client.get("/api/server", params={"invite": invite}).json()
    assert (info["name"], info["is_invite_valid"]) == ("Friends", True)
    body = {"username": "nia", "password": PASSWORD}
    assert client.post("/auth/join", json={"invite": invite}).status_code == 403
    assert client.post("/auth/register", json=body).status_code == 403
    register(client, "nia", invite=invite)
    again = {"username": "noa", "password": PASSWORD, "invite": invite}
    assert client.post("/auth/register", json=again).status_code == 403, "used up"
    login(client, "mia", PASSWORD)


def test_a_taken_name_does_not_use_up_an_invite(client, admin, member):
    invite = admin.post("/api/invites", json={"max_uses": 1}).json()["code"]
    body = {"username": "mia", "password": PASSWORD, "invite": invite}
    assert client.post("/auth/register", json=body).status_code == 409
    register(client, "nia", invite=invite)


def test_the_last_use_of_an_invite_is_taken_once(client, admin):
    admin.put("/api/settings", json=SETTINGS)
    invite = admin.post("/api/invites", json={"max_uses": 1}).json()["code"]

    def attempt(number: int) -> int:
        body = {"username": f"racer{number}", "password": PASSWORD, "invite": invite}
        return client.post("/auth/register", json=body).status_code

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(attempt, range(6))) == [201, 403, 403, 403, 403, 403]


def test_an_invite_replaces_the_server_password(start):
    client = start(server_password="open sesame")
    admin = login(client, "admin", ADMIN_PASSWORD)
    invite = admin.post("/api/invites", json={}).json()["code"]
    assert client.post("/auth/join", json={"password": "wrong"}).status_code == 401
    join(client, invite=invite)
    assert client.post("/auth/join", json={"invite": "made-up"}).status_code == 403


def test_invites_are_listed_and_deleted_by_those_responsible(admin, moderator, member):
    mine = moderator.post("/api/invites", json={}).json()["code"]
    admins = admin.post("/api/invites", json={}).json()["code"]
    assert [invite["code"] for invite in moderator.get("/api/invites").json()] == [mine]
    assert {invite["code"] for invite in admin.get("/api/invites").json()} == {mine, admins}
    assert moderator.delete(f"/api/invites/{admins}").status_code == 404
    assert admin.delete(f"/api/invites/{mine}").status_code == 204
    assert member.get("/api/invites").status_code == 403


# -- Removing people -----------------------------------------------------------------------------


def test_kicked_people_may_come_back(client, admin, moderator, member):
    give_role(admin, member)
    assert moderator.post(f"/api/members/{member.id}/kick").status_code == 204
    assert member.get("/api/users/me").status_code == 401
    assert "mia" not in {person["username"] for person in _state(admin)["members"]}
    login(client, "mia", PASSWORD)


def test_kicked_people_need_a_new_invite_where_invites_are_needed(client, admin, member):
    admin.put("/api/settings", json=SETTINGS)
    admin.post(f"/api/members/{member.id}/kick")
    credentials = {"username": "mia", "password": PASSWORD}
    assert client.post("/auth/login", json=credentials).status_code == 403
    invite = admin.post("/api/invites", json={}).json()["code"]
    assert client.post("/auth/login", json=credentials | {"invite": invite}).status_code == 200


def test_banned_people_stay_out_until_unbanned(client, admin, member):
    member_id = member.id
    ban = admin.put(f"/api/bans/{member_id}", json={"reason": "spam"})
    assert ban.status_code == 204
    credentials = {"username": "mia", "password": PASSWORD}
    assert client.post("/auth/login", json=credentials).status_code == 403
    refresh = {"refresh_token": member.refresh_token}
    assert client.post("/auth/refresh", json=refresh).status_code == 401
    (banned,) = admin.get("/api/bans").json()
    assert (banned["username"], banned["reason"]) == ("mia", "spam")
    assert admin.delete(f"/api/bans/{member_id}").status_code == 204
    login(client, "mia", PASSWORD)


@pytest.mark.parametrize("target", ["admin", "moderator"])
def test_nobody_removes_their_equals_or_betters(request, client, admin, moderator, target):
    other = register(client, "other")
    give_role(admin, other, "Moderator")
    target_id = request.getfixturevalue(target).id
    assert other.post(f"/api/members/{target_id}/kick").status_code == 403


def test_members_cannot_remove_people(member, guest):
    assert member.post(f"/api/members/{guest.id}/kick").status_code == 403
    assert member.put(f"/api/bans/{guest.id}", json={}).status_code == 403
    assert member.get("/api/bans").status_code == 403


def test_an_administrator_can_reset_a_forgotten_password(client, admin, moderator, member):
    path = f"/api/members/{member.id}/password-reset"
    assert moderator.post(path).status_code == 403
    password = admin.post(path).json()["password"]
    assert member.get("/api/users/me").status_code == 401
    login(client, "mia", password)
