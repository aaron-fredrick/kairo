"""Usable with a keyboard, on a phone, and by people who need contrast or a screen reader."""

import pytest
from axe_playwright_python.sync_playwright import Axe
from conftest import message_field, say
from playwright.sync_api import Page, expect

PHONE = {"viewport": {"width": 360, "height": 740}, "has_touch": True}


def _require_accessible(page: Page) -> None:
    page.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')")
    rules = {"runOnly": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]}
    results = Axe().run(page, options=rules)
    assert results.violations_count == 0, results.generate_report()


@pytest.mark.parametrize("color_scheme", ["light", "dark"])
def test_no_known_barriers(open_browser, color_scheme):
    page = open_browser(color_scheme=color_scheme)
    expect(page.get_by_role("button", name="Join as a guest")).to_be_visible()
    _require_accessible(page)

    page.get_by_role("button", name="Join as a guest").click()
    say(page, "hello")
    expect(page.locator("article:not(.pending)").filter(has_text="hello").first).to_be_visible()
    _require_accessible(page)

    page.get_by_role("button", name=" account").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    _require_accessible(page)


def test_joining_and_writing_without_a_mouse(open_browser):
    page = open_browser()
    join = page.get_by_role("button", name="Join as a guest")
    expect(join).to_be_visible()
    for _ in range(5):
        page.keyboard.press("Tab")
        if join.evaluate("button => button === document.activeElement"):
            break
    page.keyboard.press("Enter")

    expect(message_field(page)).to_be_focused()
    page.keyboard.type("no mouse needed")
    page.keyboard.press("Enter")
    expect(page.get_by_role("article").filter(has_text="no mouse needed").last).to_be_visible()


def test_a_phone_shows_channels_on_request(join):
    page = join(**PHONE)
    channels = page.get_by_role("navigation", name="Channels")
    expect(channels).not_to_be_in_viewport()
    page.get_by_role("button", name="Channels").click()
    expect(channels).to_be_in_viewport()
    page.keyboard.press("Escape")
    expect(channels).not_to_be_in_viewport()
    width = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert width[0] <= width[1], "the page scrolls sideways"
