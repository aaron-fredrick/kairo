"""The event protocol, checked against both applications that speak it."""

import json
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import httpx
import pytest
from conftest import REDIS_URL
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection, connect

from stack import Stack

PUBLIC = 1
MODERATORS = 2  # hidden from guests


@pytest.fixture(scope="module")
def stack(tmp_path_factory) -> Iterator[Stack]:
    folder = tmp_path_factory.mktemp("stack")
    with Stack(folder, redis_url=REDIS_URL, settings={"ACCESS_RECHECK_SECONDS": "0.5"}) as stack:
        yield stack


@pytest.fixture(params=["core", "gateway"])
def realtime_url(request, stack) -> str:
    return stack.core_url if request.param == "core" else stack.gateway_url


@dataclass
class Person:
    http: httpx.Client
    realtime_url: str
    username: str

    def connect(self, token: str | None = None) -> ClientConnection:
        token = (
            self.http.headers["Authorization"].removeprefix("Bearer ") if token is None else token
        )
        url = self.realtime_url.replace("http", "ws", 1)
        return connect(f"{url}/ws?token={token}", proxy=None)

    def online(self) -> set[str]:
        members = self.http.get("/api/state").json()["members"]
        return {member["username"] for member in members if member["is_online"]}


def _sign_in(stack: Stack, realtime_url: str, path: str, body: dict) -> Person:
    session = httpx.post(stack.core_url + path, json=body).raise_for_status().json()
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    http = httpx.Client(base_url=stack.core_url, headers=headers)
    return Person(http, realtime_url, session["username"])


@pytest.fixture
def join(stack, realtime_url) -> Callable[..., Person]:
    return lambda url=realtime_url: _sign_in(stack, url, "/auth/join", {})


@pytest.fixture
def admin(stack, realtime_url) -> Person:
    credentials = {"username": "admin", "password": stack.admin_password}
    return _sign_in(stack, realtime_url, "/auth/login", credentials)


def _send(socket: ClientConnection, **message) -> None:
    """Send a chat message, or another event if one is given."""
    socket.send(json.dumps({"event": "send_message", "room_id": PUBLIC, **message}))


def _receive_until(socket: ClientConnection, event: str) -> dict:
    while (body := json.loads(socket.recv(timeout=5)))["event"] != event:
        pass
    return body


def _drain(socket: ClientConnection) -> list[dict]:
    """Everything received up to now."""
    _send(socket, event="ping")
    received = []
    while (body := json.loads(socket.recv(timeout=5)))["event"] != "pong":
        received.append(body)
    return received


def test_a_message_reaches_everyone_and_has_all_fields(join):
    sender, reader = join(), join()
    with sender.connect() as writing, reader.connect() as reading:
        _send(writing, content="hello", nonce="n1")
        events = [_receive_until(socket, "new_message") for socket in (writing, reading)]
    assert events[0] == events[1]
    message = events[0]["message"]
    assert set(message) == {
        "id",
        "room_id",
        "content",
        "nonce",
        "sender",
        "created_at",
        "edited_at",
        "attachments",
        "reactions",
    }
    assert set(message["sender"]) == {"id", "username", "is_guest", "pfp_urls"}
    assert (message["content"], message["nonce"]) == ("hello", "n1")
    assert message["sender"]["username"] == sender.username


def test_core_and_the_gateway_serve_the_same_room(join, stack):
    on_core, on_gateway = join(stack.core_url), join(stack.gateway_url)
    with on_core.connect() as first, on_gateway.connect() as second:
        for sender, reader in ((first, second), (second, first)):
            _send(sender, content="across")
            assert _receive_until(reader, "new_message")["message"]["content"] == "across"
        assert {on_core.username, on_gateway.username} <= on_core.online()


def test_sending_again_repeats_the_same_message(join):
    """The server may have stopped after saving a message, before anyone else heard of it."""
    sender, reader = join(), join()
    with sender.connect() as writing, reader.connect() as reading:
        _send(writing, content="once", nonce="again")
        first = _receive_until(writing, "new_message")
        assert _receive_until(reading, "new_message") == first
        _send(writing, content="once", nonce="again")
        assert _receive_until(writing, "new_message") == first
        assert _receive_until(reading, "new_message") == first


@pytest.mark.parametrize(
    "data",
    [
        "not json",
        "[]",
        '"text"',
        "{}",
        '{"content": 5}',
        '{"event": "pfp_updated"}',
        '{"event": 5}',
        '{"event": "send_message", "room_id": "1", "content": "x"}',
        b"\x00\x01",
    ],
)
def test_bad_input_is_answered_with_an_error(join, data):
    sender, reader = join(), join()
    with sender.connect() as writing, reader.connect() as reading:
        _drain(reading)
        writing.send(data)
        error = _receive_until(writing, "error")
        assert set(error) == {"event", "detail", "nonce", "retry"}
        assert error["detail"]
        assert error["retry"] is False
        assert [body for body in _drain(reading) if body["event"] != "presence_update"] == []


def test_a_refused_message_names_its_nonce(join):
    with join().connect() as socket:
        _send(socket, nonce="n1", attachments=[{"upload_id": "missing"}])
        assert _receive_until(socket, "error")["nonce"] == "n1"


@pytest.mark.parametrize("room_id", [MODERATORS, 9999, 10**12])
def test_hidden_rooms_look_like_missing_ones(join, room_id):
    with join().connect() as socket:
        _send(socket, room_id=room_id, content="hello?", nonce="n1")
        error = _receive_until(socket, "error")
        assert (error["detail"], error["retry"]) == ("Channel not found", False)


@pytest.mark.parametrize("token", ["", "x.y.z"])
def test_connections_are_refused(join, token):
    with pytest.raises(InvalidStatus) as refusal:
        join().connect(token)
    assert refusal.value.response.status_code == 403


@pytest.mark.parametrize("is_silent", [True, False])
def test_signing_out_ends_the_connection(join, is_silent):
    person = join()
    with person.connect() as socket:
        _drain(socket)
        person.http.post("/auth/logout").raise_for_status()
        if not is_silent:
            _send(socket, content="still here?")
        with pytest.raises(ConnectionClosed) as end:
            _receive_until(socket, "new_message")
        assert end.value.rcvd.code == 1008


def test_presence_counts_people_not_connections(join):
    watcher, person = join(), join()

    def next_change(socket: ClientConnection) -> dict:
        while True:
            change = _receive_until(socket, "presence_update")
            if change["user"]["username"] == person.username:
                return change

    with watcher.connect() as watching:
        with person.connect() as first:
            _drain(first)
            change = next_change(watching)
            assert set(change) == {"event", "user", "is_online"}
            assert set(change["user"]) == {"id", "username", "is_guest", "pfp_urls"}
            assert change["is_online"]
            with person.connect() as second:
                _drain(second)
                assert next_change(watching)["is_online"]
            assert person.username in watcher.online()
        # Closing one of two connections announced nothing, so the next change is the real end.
        assert not next_change(watching)["is_online"]
        assert person.username not in watcher.online()


def test_typing_is_passed_on_but_not_too_often(join):
    typist, reader = join(), join()
    with typist.connect() as typing, reader.connect() as reading:
        _drain(reading)
        for _ in range(3):
            _send(typing, event="typing")
        event = _receive_until(reading, "typing")
        assert set(event) == {"event", "room_id", "user_id"}
        assert event["room_id"] == PUBLIC
        _drain(typing)
        assert [body for body in _drain(reading) if body["event"] == "typing"] == []


def test_typing_in_a_hidden_room_is_ignored(join, admin):
    with join().connect() as typing, admin.connect() as reading:
        _send(typing, event="typing", room_id=MODERATORS)
        _drain(typing)
        assert [body for body in _drain(reading) if body["event"] == "typing"] == []


def test_rooms_open_and_close_while_connected(join, admin):
    """The app hears of a change only once its connection follows the new rooms."""
    with join().connect() as socket:
        _drain(socket)
        room = {"name": f"room-{uuid.uuid4().hex[:8]}"}
        room_id = admin.http.post("/api/rooms", json=room).raise_for_status().json()["id"]
        _receive_until(socket, "server_changed")
        path = f"/api/rooms/{room_id}"
        admin.http.post(f"{path}/messages", json={"content": "welcome"}).raise_for_status()
        assert _receive_until(socket, "new_message")["message"]["content"] == "welcome"

        admin.http.put(path, json=room | {"is_private": True}).raise_for_status()
        _receive_until(socket, "server_changed")
        admin.http.post(f"{path}/messages", json={"content": "secret"}).raise_for_status()
        assert [body for body in _drain(socket) if body["event"] == "new_message"] == []


def test_kicked_people_are_disconnected_at_once(join, admin):
    person = join()
    with person.connect() as socket:
        _drain(socket)
        user_id = person.http.get("/api/users/me").json()["id"]
        admin.http.post(f"/api/members/{user_id}/kick").raise_for_status()
        with pytest.raises(ConnectionClosed) as end:
            _receive_until(socket, "never")
        assert end.value.rcvd.code == 1008


def test_edits_reactions_and_deletions_arrive(join):
    writer, reader = join(), join()
    with reader.connect() as socket:
        path = f"/api/rooms/{PUBLIC}/messages"
        message = writer.http.post(path, json={"content": "helo"}).json()
        path += f"/{message['id']}"
        writer.http.patch(path, json={"content": "hello"}).raise_for_status()
        assert _receive_until(socket, "message_updated")["message"]["content"] == "hello"
        reader.http.put(f"{path}/reactions/\U0001f44d").raise_for_status()
        reaction = _receive_until(socket, "reaction_changed")
        assert (reaction["message_id"], reaction["is_added"]) == (message["id"], True)
        writer.http.delete(path).raise_for_status()
        assert _receive_until(socket, "message_deleted")["message_id"] == message["id"]


def test_too_large_messages_do_not_reach_the_room(join):
    sender, reader = join(), join()
    with sender.connect() as writing, reader.connect() as reading:
        _drain(reading)
        _send(writing, content="x" * 100_000)
        with pytest.raises((ConnectionClosed, AssertionError)):
            raise AssertionError(_receive_until(writing, "error")["detail"])
        assert [body for body in _drain(reading) if body["event"] == "new_message"] == []


def test_tokens_stay_out_of_the_logs(join, stack):
    person = join()
    with person.connect() as socket:
        _drain(socket)
    token = person.http.headers["Authorization"].removeprefix("Bearer ")
    for service in stack.services:
        assert token not in service.read_log(), service.name
