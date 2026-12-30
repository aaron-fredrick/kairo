from concurrent.futures import ThreadPoolExecutor

import pytest


def _names(person) -> set[str]:
    return {room["name"] for room in person.get("/api/rooms").json()}


def test_channels_are_listed_by_role(admin, moderator, guest, rooms):
    assert _names(admin) == {"public", "admins", "moderators"}
    assert _names(moderator) == {"public", "moderators"}
    assert _names(guest) == {"public"}


def test_hidden_rooms_look_like_missing_rooms(admin, guest, rooms):
    """Guests used to be able to read the admin room's history."""
    admin.send(rooms["admins"], "secret plans")
    hidden = guest.get(f"/api/rooms/{rooms['admins']}/messages")
    missing = guest.get("/api/rooms/9999/messages")
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert admin.get(f"/api/rooms/{rooms['admins']}/messages").status_code == 200


@pytest.mark.parametrize("number", [0, -1, 2**31, 10**30])
def test_impossible_ids_are_simply_missing(guest, number):
    assert guest.get(f"/api/rooms/{number}/messages").status_code == 404
    assert guest.delete(f"/api/rooms/1/messages/{number}").status_code == 404


def test_guests_cannot_post_to_hidden_rooms(guest, rooms):
    path = f"/api/rooms/{rooms['moderators']}/messages"
    assert guest.post(path, json={"content": "hello"}).status_code == 404


def test_history_is_paged(guest, rooms):
    path = f"/api/rooms/{rooms['public']}/messages"
    ids = [guest.send(rooms["public"], f"message {number}")["id"] for number in range(5)]

    def fetch(**params) -> list[int]:
        return [message["id"] for message in guest.get(path, params=params).json()]

    assert fetch() == ids
    assert fetch(limit=2) == ids[3:]
    assert fetch(limit=2, before=ids[3]) == ids[1:3]
    assert fetch(limit=2, after=ids[1]) == ids[2:4]
    assert fetch(after=ids[-1]) == []
    assert guest.get(path, params={"before": 1, "after": 1}).status_code == 400
    assert guest.get(path, params={"limit": 1000}).status_code == 422


def test_a_message_carries_what_the_web_app_shows(guest, rooms):
    guest.send(rooms["public"], "hi")
    (message,) = guest.get(f"/api/rooms/{rooms['public']}/messages").json()
    assert message["content"] == "hi"
    assert message["sender"]["username"] == guest.username
    assert message["sender"]["pfp_urls"] is None
    assert message["attachments"] == []
    assert message["created_at"].endswith("Z")


@pytest.mark.parametrize("content", ["", "   ", "x" * 4001])
def test_message_text_is_checked(guest, rooms, content):
    path = f"/api/rooms/{rooms['public']}/messages"
    assert guest.post(path, json={"content": content}).status_code == 422


def test_direct_messages_stay_between_two_people(admin, guest, other_guest, client):
    path = f"/api/dm/{other_guest.username}"
    assert guest.post(path, json={"content": "psst"}).status_code == 201
    other_guest.post(f"/api/dm/{guest.username}", json={"content": "what?"})

    conversation = [message["content"] for message in guest.get(path).json()]
    assert conversation == ["psst", "what?"]
    assert admin.get(path).json() == []


def test_only_staff_message_admins_directly(admin, moderator, guest):
    message = {"content": "hello"}
    assert guest.post("/api/dm/admin", json=message).status_code == 403
    assert moderator.post("/api/dm/admin", json=message).status_code == 201
    assert admin.post(f"/api/dm/{guest.username}", json=message).status_code == 201
    assert guest.post("/api/dm/nobody", json=message).status_code == 404


def test_sending_again_does_not_save_twice(guest, other_guest, rooms):
    path = f"/api/rooms/{rooms['public']}/messages"
    message = {"content": "hello", "nonce": "same"}
    first = guest.post(path, json=message)
    second = guest.post(path, json=message)
    assert first.json() == second.json()
    # Another person's nonce is their own.
    assert other_guest.post(path, json=message).json()["id"] != first.json()["id"]
    assert len(guest.get(path).json()) == 2


def test_a_nonce_belongs_to_one_room(admin, rooms):
    message = {"content": "hello", "nonce": "same"}
    admin.post(f"/api/rooms/{rooms['public']}/messages", json=message)
    response = admin.post(f"/api/rooms/{rooms['admins']}/messages", json=message)
    assert response.status_code == 400


def test_a_refused_message_can_be_sent_again(guest, rooms):
    """The nonce must not stay taken when saving the message failed."""
    path = f"/api/rooms/{rooms['public']}/messages"
    refused = {"content": "hi", "nonce": "n", "attachments": [{"upload_id": "missing"}]}
    assert guest.post(path, json=refused).status_code == 404
    assert guest.get(path).json() == []
    assert guest.post(path, json={"content": "corrected", "nonce": "n"}).status_code == 201
    assert [message["content"] for message in guest.get(path).json()] == ["corrected"]


def test_simultaneous_copies_are_saved_once(guest, rooms):
    path = f"/api/rooms/{rooms['public']}/messages"
    message = {"content": "hello", "nonce": "same"}
    with ThreadPoolExecutor(5) as pool:
        responses = list(pool.map(lambda _: guest.post(path, json=message), range(5)))
    assert {response.status_code for response in responses} == {201}
    assert len({response.json()["id"] for response in responses}) == 1


def test_server_info_needs_no_account(start):
    info = start(server_password="x", realtime_url="wss://live.example.org").get("/api/server")
    assert info.json() == {
        "name": "Kairo",
        "join_policy": "open",
        "allow_guests": True,
        "needs_password": True,
        "is_invite_valid": None,
        "realtime_url": "wss://live.example.org",
    }
