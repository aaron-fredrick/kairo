"""Check a running server from the outside: sign in, chat live, share a picture, see its preview.

    uv run --project apps/core python dev/check_setup.py http://localhost

It leaves two guests and a message behind, so use it on a new server.
"""

import asyncio
import io
import json
import sys

import httpx
from PIL import Image
from websockets.asyncio.client import connect

WAIT_SECONDS = 60


async def main(url: str) -> None:
    async with asyncio.timeout(WAIT_SECONDS), httpx.AsyncClient(base_url=url, timeout=10) as http:
        assert "<html" in (await http.get("/")).text, "the web app is missing"
        for path in ("/internal/authorize", "/internal/previews/1", "/internal/storage"):
            answer = await http.get(path)
            assert answer.status_code == 404, f"{path} can be reached from outside"

        sender, reader = [await _join(http) for _ in range(2)]
        live = f"{url.replace('http', 'ws', 1)}/ws?token={reader}"
        async with connect(live, proxy=None) as socket:
            message = await _send_picture(http, sender)
            attachment = message["attachments"][0]
            await _hear(socket, lambda event: event.get("message", {}).get("id") == message["id"])
            print("ok: a message arrived live")
            await _hear(socket, lambda event: event["event"] == "thumbnails_ready")

        preview = await http.get(attachment["thumbnails"]["128"], headers=_as(reader))
        assert preview.raise_for_status().headers["content-type"] == "image/webp"
        print("ok: a picture was stored, and its preview made")


async def _join(http: httpx.AsyncClient) -> str:
    response = await http.post("/auth/join", json={})
    return response.raise_for_status().json()["access_token"]


async def _send_picture(http: httpx.AsyncClient, token: str) -> dict:
    picture = io.BytesIO()
    Image.effect_noise((300, 200), 50).save(picture, format="PNG")
    files = {"file": ("check.png", picture.getvalue())}
    upload = await http.post("/api/data/upload/file", files=files, headers=_as(token))
    body = {
        "content": "checking",
        "attachments": [{"upload_id": upload.raise_for_status().json()["upload_id"]}],
    }
    response = await http.post("/api/rooms/1/messages", json=body, headers=_as(token))
    return response.raise_for_status().json()


async def _hear(socket, is_expected) -> None:
    async for text in socket:
        if is_expected(json.loads(text)):
            return
    raise AssertionError("the live connection ended")


def _as(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1].rstrip("/")))
