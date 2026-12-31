"""What people do every day, in real browsers."""

import io
import uuid

from conftest import message_field, say
from PIL import Image
from playwright.sync_api import Page, expect


def _unique(text: str) -> str:
    """The server keeps what earlier tests wrote."""
    return f"{text} {uuid.uuid4().hex[:8]}"


def _message(page: Page, text: str):
    return page.get_by_role("article").filter(has_text=text)


def _choose(page: Page, text: str, action: str) -> None:
    message = _message(page, text)
    message.hover()
    message.get_by_role("button", name="More actions").click()
    page.get_by_role("menuitem", name=action).click()


def test_two_people_chat(join):
    writer, reader = join(), join()
    text = _unique("hello")
    say(writer, text)
    expect(_message(reader, text)).to_be_visible()

    _choose(writer, text, "Edit message")
    editor = writer.get_by_role("textbox", name="Edit message")
    editor.fill(f"{text} again")
    editor.press("Enter")
    expect(_message(reader, f"{text} again")).to_contain_text("(edited)")

    _choose(writer, text, "Delete message")
    writer.get_by_role("dialog").get_by_role("button", name="Delete message").click()
    expect(_message(reader, text)).to_have_count(0)


def test_a_picture_gets_a_preview(join):
    writer, reader = join(), join()
    picture = io.BytesIO()
    Image.effect_noise((300, 200), 50).save(picture, format="PNG")
    name = f"{_unique('holiday')}.png"
    writer.locator("input[type=file][multiple]").set_input_files(
        {"name": name, "mimeType": "image/png", "buffer": picture.getvalue()}
    )
    expect(writer.get_by_role("list", name="Files to send")).to_contain_text(name)
    text = _unique("look")
    message_field(writer).fill(text)
    writer.get_by_role("button", name="Send", exact=True).click()  # waits for the upload

    preview = _message(reader, text).get_by_role("img", name=name)
    expect(preview).to_be_visible()
    # A picture that cannot be loaded is visible too, but has no size of its own.
    reader.wait_for_function("picture => picture.naturalWidth > 0", arg=preview.element_handle())


def test_messages_are_still_there_after_a_reload(join):
    page = join()
    text = _unique("remember")
    say(page, text)
    expect(page.locator("article:not(.pending)").filter(has_text=text)).to_be_visible()
    page.reload()
    expect(_message(page, text)).to_be_visible()


def test_an_invited_person_creates_an_account(admin, open_browser):
    admin.get_by_role("button", name="Invite people").click()
    admin.get_by_role("button", name="Create a link").click()
    link = admin.get_by_role("textbox", name="Invite link").input_value()

    page = open_browser(link)
    username = f"mia-{uuid.uuid4().hex[:8]}"
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill("a-good-long-password")
    page.get_by_role("button", name="Create an account").click()
    expect(message_field(page)).to_be_visible()
    page.get_by_role("button", name=" account").click()
    expect(page.get_by_role("dialog", name=username)).to_be_visible()


def test_administrators_see_who_is_online(admin, join):
    guest = join()
    guest.get_by_role("button", name=" account").click()
    name = guest.get_by_role("dialog").get_by_role("heading", level=2).first.inner_text()

    admin.get_by_role("button", name="Manage server").click()
    admin.get_by_role("menuitem", name="Dashboard").click()
    dashboard = admin.get_by_role("dialog", name="Dashboard")
    expect(dashboard).to_contain_text(name)
