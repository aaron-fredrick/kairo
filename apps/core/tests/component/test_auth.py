from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.component.conftest import ADMIN_PASSWORD, PASSWORD, join, login, register


def test_guests_get_an_account_each(client):
    first, second = join(client), join(client)
    assert first.username != second.username
    profile = first.get("/api/users/me").json()
    assert profile["is_guest"] is True


def test_a_new_guest_never_inherits_messages(client, other_guest):
    """Reused guest accounts used to show the previous guest's private messages."""
    leaver = join(client)
    other_guest.post(f"/api/dm/{leaver.username}", json={"content": "for you only"})
    leaver.post("/auth/logout")

    for _ in range(5):
        newcomer = join(client)
        assert newcomer.username != leaver.username
        assert newcomer.get(f"/api/dm/{other_guest.username}").json() == []


@pytest.mark.parametrize(
    ("username", "password"),
    [("admin", "wrong"), ("nobody", ADMIN_PASSWORD), ("admin", "x" * 100), ("admin", "")],
)
def test_login_rejects_wrong_credentials(client, username, password):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid username or password"}


def test_guests_cannot_log_in_with_a_password(client, guest):
    credentials = {"username": guest.username, "password": ""}
    assert client.post("/auth/login", json=credentials).status_code == 401


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer junk"}, {"Authorization": "x"}])
def test_requests_need_a_valid_token(client, header):
    assert client.get("/api/users/me", headers=header).status_code == 401


def test_a_refresh_token_is_not_an_access_token(client, guest):
    headers = {"Authorization": f"Bearer {guest.refresh_token}"}
    assert client.get("/api/users/me", headers=headers).status_code == 401


def test_refresh_keeps_the_account_and_works_once(client, guest):
    body = {"refresh_token": guest.refresh_token}
    first = client.post("/auth/refresh", json=body)
    assert first.status_code == 200
    assert first.json()["username"] == guest.username
    assert client.post("/auth/refresh", json=body).status_code == 401

    replacement = {"refresh_token": first.json()["refresh_token"]}
    assert client.post("/auth/refresh", json=replacement).status_code == 200


def test_logout_ends_the_session_at_once(client, guest):
    assert guest.post("/auth/logout").status_code == 204
    assert guest.get("/api/users/me").status_code == 401
    body = {"refresh_token": guest.refresh_token}
    assert client.post("/auth/refresh", json=body).status_code == 401


def test_logout_leaves_other_devices_signed_in(client, admin):
    other_device = login(client, "admin", ADMIN_PASSWORD)
    admin.post("/auth/logout")
    assert other_device.get("/api/users/me").status_code == 200


def test_the_cookie_only_works_for_reading(client, guest):
    cookies = {"Cookie": f"kairo_token={guest.token}"}
    assert client.get("/api/users/me", headers=cookies).status_code == 200
    assert client.post("/auth/logout", headers=cookies).status_code == 401


def test_a_private_server_asks_for_its_password(start):
    client = start(server_password="let-me-in")
    assert client.post("/auth/join", json={}).status_code == 401
    assert client.post("/auth/join", json={"password": "wrong"}).status_code == 401
    assert client.post("/auth/join", json={"password": "let-me-in"}).status_code == 200


def test_the_guest_limit_is_enforced(start):
    client = start(guest_limit=2)
    first, _ = join(client), join(client)
    assert client.post("/auth/join", json={}).status_code == 503
    first.post("/auth/logout")
    assert client.post("/auth/join", json={}).status_code == 200


def test_simultaneous_guests_cannot_exceed_the_limit(start):
    client = start(guest_limit=2)
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: client.post("/auth/join", json={}), range(8)))
    assert sorted(answer.status_code for answer in answers) == [200] * 2 + [503] * 6


def test_registered_accounts(client):
    person = register(client, "Mia.K")
    assert person.username == "mia.k", "names are lowercase, so nobody can imitate a spelling"
    assert login(client, "MIA.K", PASSWORD).id == person.id
    taken = {"username": "mIa.k", "password": PASSWORD}
    assert client.post("/auth/register", json=taken).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"username": "x"},
        {"username": "a b"},
        {"username": ".dot"},
        {"username": "m\u0456a"},  # looks like "mia" with a Cyrillic letter
        {"password": "short"},
        {"password": "\u00e9" * 40},
    ],
)
def test_registration_checks_names_and_passwords(client, changes):
    body = {"username": "someone", "password": PASSWORD, **changes}
    assert client.post("/auth/register", json=body).status_code == 422


def test_a_guest_can_become_a_member(client, guest, rooms):
    guest.send(rooms["public"], "from my guest time")
    claim = {"username": "Gus", "password": PASSWORD}
    claimed = guest.post("/api/users/me/claim", json=claim)
    assert claimed.json()["username"] == "gus"
    assert claimed.json()["is_guest"] is False
    (message,) = login(client, "gus", PASSWORD).get(f"/api/rooms/{rooms['public']}/messages").json()
    assert message["sender"]["username"] == "gus"
    assert guest.post("/api/users/me/claim", json=claim | {"username": "x2"}).status_code == 400


def test_a_guest_cannot_claim_a_taken_name(client, guest, member):
    claim = {"username": member.username, "password": PASSWORD}
    assert guest.post("/api/users/me/claim", json=claim).status_code == 409
    assert guest.get("/api/users/me").json()["username"] == guest.username


def test_changing_the_password_signs_out_other_devices(client, member):
    other_device = login(client, member.username, PASSWORD)
    path = "/api/users/me/password"
    new = "another-long-password"
    wrong = {"current_password": "wrong", "new_password": new}
    assert member.post(path, json=wrong).status_code == 400
    right = {"current_password": PASSWORD, "new_password": new}
    assert member.post(path, json=right).status_code == 204
    assert member.get("/api/users/me").status_code == 200
    assert other_device.get("/api/users/me").status_code == 401
    login(client, member.username, new)


def test_password_guessing_is_slowed_down(client, member):
    def attempt(username: str, password: str) -> int:
        body = {"username": username, "password": password}
        return client.post("/auth/login", json=body).status_code

    assert [attempt("Mia", "wrong") for _ in range(10)] == [401] * 10
    assert attempt("mia", PASSWORD) == 429
    assert attempt("admin", ADMIN_PASSWORD) == 200, "other accounts are not affected"


def test_signing_in_resets_the_count(client, member):
    for _ in range(3):
        for _ in range(8):
            client.post("/auth/login", json={"username": "mia", "password": "wrong"})
        login(client, "mia", PASSWORD)


def test_joining_is_limited(start):
    client = start(joins_per_hour=2)
    join(client)
    register(client, "mia")
    assert client.post("/auth/join", json={}).status_code == 429


def test_a_restart_keeps_accounts_and_the_admin_password(start):
    first = start()
    guest = join(first)
    second = start(admin_password="changed-in-the-config")
    headers = {"Authorization": f"Bearer {guest.token}"}
    assert second.get("/api/users/me", headers=headers).status_code == 200
    login(second, "admin", ADMIN_PASSWORD)
