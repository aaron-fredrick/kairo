"""What core offers the gateway."""

import pytest

from tests.component.conftest import join

SECRET = "internal-secret-that-is-long-enough"
HEADERS = {"X-Internal-Secret": SECRET}


@pytest.fixture
def client(start, monkeypatch):
    from fakeredis.aioredis import FakeRedis

    monkeypatch.setattr(
        "kairo_core.container.Redis.from_url", lambda *_args, **_options: FakeRedis()
    )
    return start(internal_secret=SECRET, redis_url="redis://unused")


def _authorize(client, token: str):
    return client.post("/internal/authorize", headers=HEADERS, json={"token": token})


def _session(client, guest) -> dict:
    body = _authorize(client, guest.token).json()
    return {"session_id": body["session_id"], "user_id": body["user"]["id"]}


def test_authorize_says_who_connects(client, guest):
    response = _authorize(client, guest.token)
    assert response.status_code == 200
    assert response.json()["user"]["username"] == guest.username
    assert response.json()["room_ids"] == [1]
    assert _authorize(client, guest.refresh_token).status_code == 401


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Secret": "wrong"}])
@pytest.mark.parametrize("path", ["authorize", "recheck", "messages"])
def test_only_the_gateway_may_ask(client, headers, path):
    body = {"token": "x", "session_id": "x", "user_id": 1, "room_id": 1, "message": {}}
    response = client.post(f"/internal/{path}", headers=headers, json=body)
    assert response.status_code == 403


def test_without_a_secret_there_is_no_internal_api(start):
    client = start()
    assert _authorize(client, join(client).token).status_code == 404


def test_recheck_notices_a_signed_out_session(client, guest):
    session = _session(client, guest)
    path = "/internal/recheck"
    assert client.post(path, headers=HEADERS, json=session).json() == {"room_ids": [1]}
    guest.post("/auth/logout")
    assert client.post(path, headers=HEADERS, json=session).status_code == 401


def test_messages_are_sent_on_behalf_of_the_session(client, guest):
    def send(message: dict):
        body = _session(client, guest) | {"room_id": 1, "message": message}
        return client.post("/internal/messages", headers=HEADERS, json=body)

    assert send({"content": "hi", "nonce": "n1"}).json() == {"earlier_event": None}
    again = send({"content": "hi", "nonce": "n1"}).json()["earlier_event"]
    assert again["event"] == "new_message"
    assert (again["message"]["nonce"], again["message"]["content"]) == ("n1", "hi")
    assert len(guest.get("/api/rooms/1/messages").json()) == 1

    refused = send({"content": ""})
    assert refused.status_code == 400
    assert "text or an attachment" in refused.json()["detail"]
