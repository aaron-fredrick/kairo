import pytest
from starlette.websockets import WebSocketDisconnect

from tests.component.conftest import join
from tests.pictures import make_image

SEND = {"event": "send_message", "room_id": 1}


def _receive_until(socket, event: str) -> dict:
    for _ in range(20):
        body = socket.receive_json()
        if body["event"] == event:
            return body
    raise AssertionError(f"no {event} event")


def _drain(socket) -> list[dict]:
    """Everything received up to now."""
    socket.send_json({"event": "ping"})
    received = []
    while (body := socket.receive_json())["event"] != "pong":
        received.append(body)
    return received


def test_messages_reach_everyone_in_the_room(guest, other_guest, rooms):
    room_id = rooms["public"]
    with guest.connect() as sender, other_guest.connect() as reader:
        sender.send_json(SEND | {"content": "hello", "nonce": "n1"})
        for socket in (sender, reader):
            message = _receive_until(socket, "new_message")["message"]
            assert message["content"] == "hello"
            assert message["nonce"] == "n1"
            assert message["sender"]["username"] == guest.username

    (saved,) = guest.get(f"/api/rooms/{room_id}/messages").json()
    assert saved["id"] == message["id"]


def test_messages_arrive_once_after_the_room_was_empty(guest, rooms):
    """Every time a room emptied, later messages used to arrive once more often."""
    for _ in range(3):
        with guest.connect() as socket:
            _drain(socket)
    with guest.connect() as socket:
        socket.send_json(SEND | {"content": "once"})
        _receive_until(socket, "new_message")
        assert [body for body in _drain(socket) if body["event"] == "new_message"] == []


def test_messages_stay_in_their_room(admin, guest, rooms):
    with guest.connect() as socket:
        _drain(socket)
        admin.send(rooms["admins"], "secret")
        assert _drain(socket) == []


def test_previews_are_announced_after_the_message(guest, rooms):
    upload_id = guest.upload("a.png", make_image())
    with guest.connect() as socket:
        socket.send_json(SEND | {"attachments": [{"upload_id": upload_id}]})
        message = _receive_until(socket, "new_message")
        ready = _receive_until(socket, "thumbnails_ready")
    assert ready["attachment_id"] == message["message"]["attachments"][0]["attachment_id"]
    assert guest.get(ready["thumbnails"]["128"]).status_code == 200


def test_new_avatars_are_announced(guest, other_guest, rooms):
    staged = guest.post("/api/data/upload/pfp", files={"file": ("me.png", make_image())}).json()
    with other_guest.connect() as socket:
        guest.post("/api/users/me/pfp", json={"pfp_upload_id": staged["pfp_upload_id"]})
        assert _receive_until(socket, "pfp_updated")["user_id"] == guest.id


@pytest.mark.parametrize("kind", ["no token", "refresh token"])
def test_connections_are_refused(guest, kind):
    token = "" if kind == "no token" else guest.refresh_token
    with pytest.raises(WebSocketDisconnect) as refusal:
        with guest.client.websocket_connect(f"/ws?token={token}"):
            pass
    assert refusal.value.code == 1008


def test_hidden_channels_cannot_be_written_to(guest, rooms):
    with guest.connect() as socket:
        socket.send_json({"event": "send_message", "room_id": rooms["admins"], "content": "hi"})
        assert _receive_until(socket, "error")["detail"] == "Channel not found"


@pytest.mark.parametrize(
    "text", ["not json", "[]", "{}", '{"content": 5}', '{"event": "pfp_updated"}']
)
def test_bad_input_gets_an_error_and_keeps_the_connection(guest, other_guest, rooms, text):
    with guest.connect() as socket, other_guest.connect() as reader:
        _drain(reader)
        socket.send_text(text)
        assert _receive_until(socket, "error")["detail"]
        assert _drain(reader) == [], "others must not see what was refused"


def test_a_refused_attachment_reports_the_nonce(guest, rooms):
    with guest.connect() as socket:
        socket.send_json(SEND | {"nonce": "n1", "attachments": [{"upload_id": "missing"}]})
        assert _receive_until(socket, "error")["nonce"] == "n1"


def test_signing_out_stops_an_open_connection(guest, rooms):
    with guest.connect() as socket:
        _drain(socket)
        guest.post("/auth/logout")
        socket.send_json(SEND | {"content": "still here?"})
        with pytest.raises(WebSocketDisconnect) as end:
            _receive_until(socket, "new_message")
        assert end.value.code == 1008


def test_a_silent_connection_also_ends_after_signing_out(start):
    guest = join(start(access_recheck_seconds=0.05))
    with guest.connect() as socket:
        guest.post("/auth/logout")
        with pytest.raises(WebSocketDisconnect) as end:
            _receive_until(socket, "new_message")
        assert end.value.code == 1008


def test_presence_counts_people_not_connections(guest, other_guest):
    def online() -> set[str]:
        members = other_guest.get("/api/state").json()["members"]
        return {member["username"] for member in members if member["is_online"]}

    def goodbyes(socket) -> list[dict]:
        return [body for body in _drain(socket) if body.get("is_online") is False]

    with other_guest.connect() as watcher:
        with guest.connect() as first:
            _drain(first)
            with guest.connect() as second:
                _drain(second)
                assert online() == {guest.username, other_guest.username}
            assert guest.username in online()
            assert goodbyes(watcher) == []
        gone = _receive_until(watcher, "presence_update")
        assert (gone["is_online"], gone["user"]["username"]) == (False, guest.username)
        assert online() == {other_guest.username}


def test_typing_is_shown_to_the_channel_only(moderator, guest, rooms):
    with moderator.connect() as typist, guest.connect() as reader:
        _drain(reader)
        typist.send_json({"event": "typing", "room_id": rooms["public"]})
        typing = _receive_until(reader, "typing")
        assert (typing["room_id"], typing["user_id"]) == (rooms["public"], moderator.id)
        typist.send_json({"event": "typing", "room_id": rooms["public"]})
        _drain(typist)
        assert _drain(reader) == [], "repeated too soon"


def test_new_channels_are_connected_before_the_app_hears_of_them(admin, guest):
    with guest.connect() as socket:
        _drain(socket)
        room = admin.post("/api/rooms", json={"name": "new"}).json()
        _receive_until(socket, "server_changed")
        admin.send(room["id"], "first")
        assert _receive_until(socket, "new_message")["message"]["content"] == "first"


def test_losing_access_to_a_channel_stops_its_events(admin, guest):
    with guest.connect() as socket:
        _drain(socket)
        admin.put("/api/rooms/1", json={"name": "public", "is_private": True})
        _receive_until(socket, "server_changed")
        admin.send(1, "secret")
        assert _drain(socket) == []


def test_kicking_ends_the_connection_at_once(admin, guest):
    with guest.connect() as socket:
        _drain(socket)
        assert admin.post(f"/api/members/{guest.id}/kick").status_code == 204
        with pytest.raises(WebSocketDisconnect) as end:
            _receive_until(socket, "never")
        assert end.value.code == 1008
