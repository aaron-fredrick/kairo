"""People with browsers, on a running Kairo."""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from playwright.sync_api import BrowserContext, Page, expect

from stack import ROOT, Stack

# Set both to test a server that is already running, as it was installed.
URL = os.environ.get("KAIRO_URL")
ADMIN_PASSWORD = os.environ.get("KAIRO_ADMIN_PASSWORD")

expect.set_options(timeout=15_000)


@dataclass(frozen=True)
class Server:
    url: str
    admin_password: str


@pytest.fixture(scope="session")
def server(tmp_path_factory) -> Iterator[Server]:
    if URL and ADMIN_PASSWORD:
        yield Server(URL.rstrip("/"), ADMIN_PASSWORD)
        return
    web = ROOT / "apps" / "web" / "dist"
    assert (web / "index.html").exists(), "build the web app first: npm run build in apps/web"
    folder = tmp_path_factory.mktemp("stack")
    with Stack(folder, workers=1, settings={"WEB_DIR": str(web)}) as stack:
        yield Server(stack.core_url, stack.admin_password)


@pytest.fixture
def open_browser(
    new_context: Callable[..., BrowserContext], server
) -> Iterator[Callable[..., Page]]:
    """Open Kairo as somebody new. Fails the test if the page reports an error."""
    problems = []

    def open_page(path: str = "/", **options) -> Page:
        page = new_context(base_url=server.url, **options).new_page()
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.goto(path)
        return page

    yield open_page
    assert problems == []


@pytest.fixture
def join(open_browser) -> Callable[..., Page]:
    def join_as_guest(**options) -> Page:
        page = open_browser(**options)
        page.get_by_role("button", name="Join as a guest").click()
        expect(message_field(page)).to_be_visible()
        return page

    return join_as_guest


@pytest.fixture
def admin(open_browser, server) -> Page:
    page = open_browser()
    page.get_by_role("button", name="Sign in").click()
    page.get_by_label("Username").fill("admin")
    page.get_by_label("Password").fill(server.admin_password)
    page.get_by_role("button", name="Sign in").click()
    expect(message_field(page)).to_be_visible()
    return page


def message_field(page: Page):
    return page.get_by_role("textbox", name="Message ")


def say(page: Page, text: str) -> None:
    message_field(page).fill(text)
    message_field(page).press("Enter")
