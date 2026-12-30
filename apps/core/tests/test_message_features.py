"""Editing, deleting, reactions, unread channels and search."""

import pytest

from tests.conftest import make_image

MESSAGES = "/api/rooms/1/messages"


def _only_message(person) -> dict:
    (message,) = person.get(MESSAGES).json()
    return message


def _is_unread(person) -> bool:
    (room,) = [room for room in person.get("/api/state").json()["rooms"] if room["id"] == 1]
    return room["is_unread"]


def test_people_edit_their_own_messages(admin, guest, other_guest):
    path = f"{MESSAGES}/{guest.send(1, 'helo')['id']}"
    edited = guest.patch(path, json={"content": "hello"}).json()
    assert edited["content"] == "hello"
    assert edited["edited_at"].endswith("Z")
    assert _only_message(guest) == edited
    assert other_guest.patch(path, json={"content": "x"}).status_code == 403
    assert admin.patch(path, json={"content": "x"}).status_code == 403
    assert guest.patch(path, json={"content": " "}).status_code == 400
    assert guest.patch(f"{MESSAGES}/999", json={"content": "x"}).status_code == 404


def test_messages_are_deleted_by_their_sender_or_a_moderator(guest, other_guest, moderator):
    first, second = guest.send(1, "one")["id"], guest.send(1, "two")["id"]
    assert other_guest.delete(f"{MESSAGES}/{first}").status_code == 403
    assert guest.delete(f"{MESSAGES}/{first}").status_code == 204
    assert moderator.delete(f"{MESSAGES}/{second}").status_code == 204
    assert guest.get(MESSAGES).json() == []


def test_a_message_is_not_reachable_through_another_channel(admin, moderator, rooms):
    message = admin.send(rooms["admins"], "secret")
    path = f"{MESSAGES}/{message['id']}"
    assert moderator.delete(path).status_code == 404
    assert moderator.put(f"{path}/reactions/\U0001f44d").status_code == 404


def test_files_of_a_deleted_message_are_gone(guest):
    upload = guest.upload("cat.png", make_image("PNG", (40, 40)))
    body = {"attachments": [{"upload_id": upload}]}
    message = guest.post(MESSAGES, json=body).json()
    url = message["attachments"][0]["file_url"]
    assert guest.get(url).status_code == 200
    guest.delete(f"{MESSAGES}/{message['id']}")
    assert guest.get(url).status_code == 404


def test_reactions_are_counted_once_per_person(guest, other_guest):
    path = f"{MESSAGES}/{guest.send(1, 'hi')['id']}/reactions"
    for person in (guest, guest, other_guest):
        assert person.put(f"{path}/\U0001f44d").status_code == 204
    (reaction,) = _only_message(guest)["reactions"]
    assert reaction == {"emoji": "\U0001f44d", "user_ids": [guest.id, other_guest.id]}
    for _ in range(2):
        assert guest.delete(f"{path}/\U0001f44d").status_code == 204
    assert _only_message(guest)["reactions"][0]["user_ids"] == [other_guest.id]


@pytest.mark.parametrize("text", ["abc", "a", "7", "<b>", "\U0001f44d" * 40, "\u0441"])
def test_a_reaction_must_be_an_emoji(guest, text):
    path = f"{MESSAGES}/{guest.send(1, 'hi')['id']}/reactions"
    assert guest.put(f"{path}/{text}").status_code == 422


@pytest.mark.parametrize("emoji", ["\u2764\ufe0f", "1\ufe0f\u20e3", "\U0001f469\u200d\U0001f4bb"])
def test_composed_emoji_are_accepted(guest, emoji):
    path = f"{MESSAGES}/{guest.send(1, 'hi')['id']}/reactions"
    assert guest.put(f"{path}/{emoji}").status_code == 204


def test_changes_reach_everyone_in_the_channel(guest, other_guest):
    message_id = guest.send(1, "hi")["id"]
    with other_guest.connect() as socket:
        guest.put(f"{MESSAGES}/{message_id}/reactions/\U0001f44d")
        guest.patch(f"{MESSAGES}/{message_id}", json={"content": "hey"})
        guest.delete(f"{MESSAGES}/{message_id}")
        seen = []
        while len(seen) < 3:
            event = socket.receive_json()
            if event["event"] != "presence_update":
                seen.append(event)
    reaction, edit, deletion = seen
    assert (reaction["event"], reaction["is_added"]) == ("reaction_changed", True)
    assert (edit["event"], edit["message"]["content"]) == ("message_updated", "hey")
    assert deletion == {"event": "message_deleted", "room_id": 1, "message_id": message_id}


def test_unread_channels(guest, other_guest):
    assert not _is_unread(other_guest)
    first = guest.send(1, "one")["id"]
    assert not _is_unread(guest), "one's own messages are read"
    assert _is_unread(other_guest)
    second = guest.send(1, "two")["id"]
    path = "/api/rooms/1/read"
    assert other_guest.put(path, json={"message_id": first}).status_code == 204
    assert _is_unread(other_guest)
    other_guest.put(path, json={"message_id": second})
    other_guest.put(path, json={"message_id": first})
    assert not _is_unread(other_guest), "reading does not go backwards"


def test_reading_ahead_does_not_hide_later_messages(guest, other_guest):
    guest.send(1, "one")
    path = "/api/rooms/1/read"
    assert other_guest.put(path, json={"message_id": 1_000_000}).status_code == 204
    assert not _is_unread(other_guest)
    guest.send(1, "two")
    assert _is_unread(other_guest)


def test_search_covers_visible_channels_only(admin, guest, rooms):
    admin.send(rooms["admins"], "the Party is secret")
    for text in ("party tonight", "100% sure", "PARTY over"):
        guest.send(1, text)

    def search(person, **params) -> list[str]:
        found = person.get("/api/search", params=params)
        assert found.status_code == 200, found.text
        return [message["content"] for message in found.json()]

    assert search(guest, q="party") == ["PARTY over", "party tonight"]
    assert len(search(admin, q="party")) == 3
    assert search(admin, q="party", room_id=rooms["admins"]) == ["the Party is secret"]
    assert search(guest, q="0%") == ["100% sure"], "wildcards are ordinary characters"
    hidden = guest.get("/api/search", params={"q": "party", "room_id": rooms["admins"]})
    assert hidden.status_code == 404


def test_writing_can_be_limited_to_roles(admin, member):
    roles = {role["name"]: role["id"] for role in admin.get("/api/state").json()["roles"]}
    quiet = {"name": "Everyone", "permissions": []}
    admin.request("PUT", f"/api/roles/{roles['Everyone']}", json=quiet)
    assert member.post(MESSAGES, json={"content": "hi"}).status_code == 403
    assert admin.post(MESSAGES, json={"content": "hi"}).status_code == 201
