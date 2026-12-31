"""Services are stopped while people send pictures, and every picture must get its previews."""

import io
import time
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from conftest import REDIS_URL
from PIL import Image

from stack import Service, Stack

PICTURES = 18
RETRY = {"JOB_RETRY_SECONDS": "2"}


def _picture(number: int) -> bytes:
    """A picture that differs from the others and takes a moment to work on."""
    output = io.BytesIO()
    Image.effect_noise((700, 700), 20 + number).save(output, format="PNG")
    return output.getvalue()


def _send_pictures(stack: Stack, disturb: Callable[[], None]) -> None:
    with httpx.Client(base_url=stack.core_url, timeout=20) as core:
        token = core.post("/auth/join", json={}).raise_for_status().json()["access_token"]
        core.headers["Authorization"] = f"Bearer {token}"
        for number in range(PICTURES):
            if number == PICTURES // 3:
                disturb()
            files = {"file": (f"{number}.png", _picture(number))}
            upload = core.post("/api/data/upload/file", files=files).raise_for_status().json()
            body = {"attachments": [{"upload_id": upload["upload_id"]}]}
            core.post("/api/rooms/1/messages", json=body).raise_for_status()

        deadline = time.monotonic() + 40
        while waiting := _count_waiting(core):
            assert time.monotonic() < deadline, f"{waiting} pictures have no previews"
            time.sleep(0.2)


def _count_waiting(core: httpx.Client) -> int:
    messages = core.get("/api/rooms/1/messages", params={"limit": 100}).raise_for_status().json()
    attachments = [attachment for message in messages for attachment in message["attachments"]]
    assert len(attachments) == PICTURES
    return sum(not attachment["thumbnails_ready"] for attachment in attachments)


@pytest.mark.parametrize("end", [Service.stop, Service.kill])
def test_one_of_two_workers_stops(tmp_path: Path, end):
    with Stack(tmp_path, workers=2, redis_url=REDIS_URL, settings=RETRY) as stack:
        _send_pictures(stack, lambda: end(stack.workers[0]))
        if end is Service.stop:
            assert "worker_stopped" in stack.workers[0].read_log()
        assert "previews_made" in stack.workers[1].read_log()


def test_the_only_worker_is_replaced(tmp_path: Path):
    """Pictures sent while no worker runs wait for the next one."""
    with Stack(tmp_path, workers=1, redis_url=REDIS_URL, settings=RETRY) as stack:
        _send_pictures(stack, lambda: _replace(stack.workers[0]))


def _replace(worker: Service) -> None:
    worker.kill()
    worker.start()
