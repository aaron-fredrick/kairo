"""The administrators' dashboard and the log of who did what."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from kairo_core.modules.audit.models import Action, AuditEntry
from tests.component.conftest import ADMIN_PASSWORD, PASSWORD, give_role, join, login, register
from tests.pictures import make_image


def activity(admin, **params) -> list[dict]:
    response = admin.get("/api/admin/activity", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def summarize(entry: dict) -> tuple:
    def name(person: dict | None) -> str | None:
        return person and person["username"]

    return entry["action"], name(entry["actor"]), name(entry["target"]), entry["detail"]


@pytest.mark.parametrize("path", ["overview", "people", "activity"])
def test_only_administrators_see_the_dashboard(client, admin, moderator, member, guest, path):
    url = f"/api/admin/{path}"
    assert client.get(url).status_code == 401
    for person in (guest, member, moderator):
        assert person.get(url).status_code == 403
    assert admin.get(url).status_code == 200
    details = {"name": "Chief", "color": None, "permissions": ["administrator"]}
    assert admin.post("/api/roles", json=details).status_code == 201
    give_role(admin, member, "Chief")
    assert member.get(url).status_code == 200


def test_overview_counts_what_is_there(client, admin, member, guest):
    guest.send(1, "one")
    guest.send(1, upload_ids=(guest.upload("a.txt", b"12345"),))
    client.post("/auth/login", json={"username": "mia", "password": "wrong"})
    with guest.connect(), member.connect():
        overview = admin.get("/api/admin/overview").json()
    expected = {
        "members": 2,
        "members_online": 1,
        "guests_online": 1,
        "messages": 2,
        "messages_today": 2,
        "files": 1,
        "files_bytes": 5,
        "failed_sign_ins_today": 1,
        "checks": {"database": True, "storage": True},
    }
    assert {name: overview[name] for name in expected} == expected


def test_people_lists_everyone_even_after_they_were_removed(client, admin, member, guest):
    member.send(1, "hello")
    assert admin.post(f"/api/members/{member.id}/kick").status_code == 204
    with guest.connect():
        body = admin.get("/api/admin/people").json()
    people = {person["username"]: person for person in body["people"]}
    assert body["total"] == len(people) == 3
    assert people["mia"]["status"] == "removed"
    assert people["mia"]["messages"] == 1
    assert people["mia"]["devices"] == 0
    assert people["mia"]["last_seen_at"]
    assert people[guest.username]["is_online"]
    assert people[guest.username]["is_guest"]
    assert people["admin"]["is_owner"]
    assert not people["admin"]["is_online"]


def test_people_can_be_searched_page_by_page(client, admin, member):
    for name in ("miax", "miao"):
        register(client, name)
    first = admin.get("/api/admin/people", params={"search": " MIA", "limit": 2}).json()
    rest = admin.get("/api/admin/people", params={"search": "mia", "limit": 2, "offset": 2}).json()
    names = [person["username"] for person in first["people"] + rest["people"]]
    assert names == ["miao", "miax", "mia"], "last seen first"
    assert first["total"] == rest["total"] == 3
    assert admin.get("/api/admin/people", params={"search": "%"}).json()["total"] == 0


def test_each_action_is_recorded_once_with_who_and_whom(client, admin, member):
    """Everything here is also what a reader sees, so the order and the names matter."""
    before = activity(admin)[0]["id"]
    member_id = member.id
    room = admin.post("/api/rooms", json={"name": "plans"}).json()
    admin.put(f"/api/rooms/{room['id']}", json={"name": "ideas"})
    message = member.send(room["id"], "a private thought")
    admin.delete(f"/api/rooms/{room['id']}/messages/{message['id']}")
    own = member.send(room["id"], "second thoughts")
    member.delete(f"/api/rooms/{room['id']}/messages/{own['id']}")
    admin.delete(f"/api/rooms/{room['id']}")
    category = admin.post("/api/categories", json={"name": "games"}).json()
    admin.delete(f"/api/categories/{category['id']}")
    role = admin.post("/api/roles", json={"name": "Host", "color": None, "permissions": []})
    assert role.status_code == 201, role.text
    give_role(admin, member, "Host")
    give_role(admin, member)
    admin.delete(f"/api/roles/{role.json()['id']}")
    code = admin.post("/api/invites", json={}).json()["code"]
    admin.delete(f"/api/invites/{code}")
    admin.post(f"/api/members/{member_id}/password-reset")
    admin.put(f"/api/bans/{member_id}", json={"reason": "spam"})
    admin.delete(f"/api/bans/{member_id}")

    entries = [entry for entry in activity(admin, limit=100) if entry["id"] > before]
    assert [summarize(entry) for entry in reversed(entries)] == [
        ("channel_created", "admin", None, "plans"),
        ("channel_updated", "admin", None, "ideas"),
        ("message_removed", "admin", "mia", "ideas"),
        ("channel_deleted", "admin", None, "ideas"),
        ("category_created", "admin", None, "games"),
        ("category_deleted", "admin", None, "games"),
        ("role_created", "admin", None, "Host"),
        ("member_roles_set", "admin", "mia", "Host"),
        ("member_roles_set", "admin", "mia", "no roles"),
        ("role_deleted", "admin", None, "Host"),
        ("invite_created", "admin", None, None),
        ("invite_deleted", "admin", "admin", None),
        ("password_reset", "admin", "mia", None),
        ("member_banned", "admin", "mia", "spam"),
        ("member_unbanned", "admin", "mia", None),
    ]
    assert all(len(entry["trace_id"]) == 32 for entry in entries)


def test_a_persons_activity(client, admin):
    guest = join(client)
    guest_name, guest_id = guest.username, guest.id
    claimed = guest.post("/api/users/me/claim", json={"username": "zoe", "password": PASSWORD})
    assert claimed.is_success, claimed.text
    client.post("/auth/login", json={"username": "zoe", "password": "not-the-password"})
    login(client, "zoe", PASSWORD).post("/auth/logout")
    join(client)  # someone else, who must not show up

    entries = activity(admin, person_id=guest_id)
    assert [summarize(entry) for entry in reversed(entries)] == [
        ("joined", "zoe", None, None),
        ("account_created", "zoe", None, f"was {guest_name}"),
        ("sign_in_failed", None, "zoe", None),
        ("signed_in", "zoe", None, None),
        ("signed_out", "zoe", None, None),
    ]
    older = activity(admin, person_id=guest_id, before_id=entries[1]["id"], limit=1)
    assert older == [entries[2]]
    assert "not-the-password" not in str(entries)


def test_a_failed_sign_in_with_an_unknown_name_is_not_recorded(client, admin):
    """The name may be a password typed into the wrong field."""
    before = activity(admin)
    client.post("/auth/login", json={"username": "hunter2", "password": ADMIN_PASSWORD})
    assert activity(admin) == before


def test_activity_is_deleted_after_a_while(client, admin):
    container = client.app.state.container
    entries = activity(admin)

    async def age_and_clean() -> None:
        async with container.open_services() as services:
            old = datetime.now(UTC) - timedelta(days=91)
            await services.audit._db.execute(update(AuditEntry).values(created_at=old))
            services.audit.record(Action.SETTINGS_CHANGED, None)
            await services.audit.delete_old(90)

    assert entries
    client.portal.call(age_and_clean)
    assert [entry["action"] for entry in activity(admin)] == ["settings_changed"]


def test_waiting_previews_are_counted(start):
    client = start()
    guest = join(client)
    guest.send(1, upload_ids=(guest.upload("a.png", make_image()),))
    admin = login(client, "admin", ADMIN_PASSWORD)
    for _ in range(100):
        if admin.get("/api/admin/overview").json()["previews_waiting"] == 0:
            return
        client.portal.call(asyncio.sleep, 0.05)
    pytest.fail("the preview was never finished")
