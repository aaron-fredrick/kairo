import io
import time
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import update

from kairo_core.modules.media.images import DOCX_MIME, clean_image, render_thumbnails
from kairo_core.modules.media.models import StagedUpload, Upload
from tests.conftest import join, make_image


def _wait_for_thumbnails(person, room_id: int) -> dict:
    for _ in range(100):
        attachment = person.get(f"/api/rooms/{room_id}/messages").json()[-1]["attachments"][0]
        if attachment["thumbnails_ready"]:
            return attachment
        time.sleep(0.05)
    raise AssertionError("previews were never made")


def test_a_file_can_be_shared_and_downloaded(guest, other_guest, rooms):
    upload_id = guest.upload("notes für dich.txt", b"hello")
    message = guest.send(rooms["public"], upload_ids=(upload_id,))
    (attachment,) = message["attachments"]
    assert attachment["filename"] == "notes für dich.txt"

    download = other_guest.get(attachment["file_url"])
    assert download.content == b"hello"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["x-content-type-options"] == "nosniff"


def test_files_are_as_private_as_their_room(admin, guest, rooms):
    """Any signed-in user used to be able to open any file by its number."""
    upload_id = admin.upload("secret.png", make_image())
    admin.send(rooms["admins"], upload_ids=(upload_id,))
    attachment = _wait_for_thumbnails(admin, rooms["admins"])

    for url in (attachment["file_url"], attachment["thumbnails"]["128"]):
        assert admin.get(url).status_code == 200
        assert guest.get(url).status_code == 404


def test_someone_elses_upload_cannot_be_used(guest, other_guest, rooms):
    upload_id = guest.upload("mine.txt", b"mine")
    body = {"attachments": [{"upload_id": upload_id}]}
    path = f"/api/rooms/{rooms['public']}/messages"
    assert other_guest.post(path, json=body).status_code == 404
    avatar = {"pfp_upload_id": upload_id}
    assert other_guest.post("/api/users/me/pfp", json=avatar).status_code == 404
    assert guest.post(path, json=body).status_code == 201
    assert guest.post(path, json=body).status_code == 404, "an upload can be used once"


@pytest.mark.parametrize("upload_id", ["../../db/victim.txt", "..\\victim.txt", "/etc/passwd", ""])
def test_upload_ids_cannot_reach_server_files(guest, rooms, tmp_path, upload_id):
    """A crafted upload ID used to read files from the data folder, and delete them."""
    victim = tmp_path / "data" / "db" / "victim.txt"
    victim.parent.mkdir(parents=True, exist_ok=True)
    victim.write_text("server file")

    body = {"content": "look", "attachments": [{"upload_id": upload_id}]}
    path = f"/api/rooms/{rooms['public']}/messages"
    assert guest.post(path, json=body).status_code == 404
    assert victim.read_text() == "server file"
    assert guest.get(path).json() == [], "nothing may be saved when an attachment is refused"


def test_uploads_have_a_size_limit(start):
    guest = join(start(upload_max_size_mb=1))
    megabyte = 1024 * 1024
    for path in ("/api/data/upload/file", "/api/data/upload/pfp"):
        for size in (megabyte + 1, 3 * megabyte):
            response = guest.post(path, files={"file": ("big.bin", b"x" * size)})
            assert response.status_code == 413
    exact = guest.post("/api/data/upload/file", files={"file": ("ok.bin", b"x" * megabyte)})
    assert exact.status_code == 201


def test_a_body_without_a_declared_size_is_limited_too(start):
    guest = join(start(upload_max_size_mb=1))

    def endless():
        for _ in range(5):
            yield b"x" * 1024 * 1024

    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    response = guest.client.post(
        "/api/data/upload/file",
        content=endless(),
        headers=headers | {"Authorization": f"Bearer {guest.token}"},
    )
    assert response.status_code == 413


def test_photo_metadata_is_removed_but_the_photo_stays_upright(guest, rooms):
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways
    exif.get_ifd(0x8825)[2] = (52.0, 22.0, 12.0)  # GPS latitude
    photo = make_image("JPEG", size=(40, 20), exif=exif)
    assert Image.open(io.BytesIO(photo)).getexif().get_ifd(0x8825)

    # The name must not matter: a renamed photo still knows where it was taken.
    upload_id = guest.upload("photo.bin", photo)
    (attachment,) = guest.send(rooms["public"], upload_ids=(upload_id,))["attachments"]
    assert attachment["mime_type"] == "image/jpeg"
    stored = Image.open(io.BytesIO(guest.get(attachment["file_url"]).content))
    assert dict(stored.getexif()) == {}
    assert stored.size == (20, 40)


def test_animations_survive_cleaning():
    frames = [Image.new("RGB", (10, 10), color) for color in ("red", "green", "blue")]
    for image_format in ("GIF", "WEBP", "PNG"):
        output = io.BytesIO()
        frames[0].save(output, format=image_format, save_all=True, append_images=frames[1:])
        cleaned, _ = clean_image(output.getvalue())
        assert Image.open(io.BytesIO(cleaned)).n_frames == 3, image_format


def test_a_file_that_only_claims_to_be_an_image_is_not_called_one(guest):
    response = guest.post(
        "/api/data/upload/file",
        files={"file": ("fake.png", b"<script>alert(1)</script>", "image/png")},
    )
    assert response.json()["mime_type"] == "application/octet-stream"


def test_previews_are_made_and_shared_between_identical_files(guest, rooms):
    image = make_image()
    for _ in range(2):
        guest.send(rooms["public"], upload_ids=(guest.upload("a.png", image),))
        attachment = _wait_for_thumbnails(guest, rooms["public"])
        preview = guest.get(attachment["thumbnails"]["512"])
        assert preview.headers["content-type"] == "image/webp"
    wrong_size = attachment["thumbnails"]["512"].replace("size=512", "size=7")
    assert guest.get(wrong_size).status_code == 400


def _docx(image: bytes | None) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as document:
        document.writestr("word/document.xml", "<w/>")
        if image:
            document.writestr("word/media/image1.png", image)
    return output.getvalue()


@pytest.mark.parametrize(
    ("data", "mime_type", "is_red"),
    [
        (_docx(make_image()), DOCX_MIME, True),
        (_docx(None), DOCX_MIME, False),
        (b"broken", DOCX_MIME, False),
        (b"broken", "application/pdf", False),
        (b"text", "text/plain", False),
    ],
)
def test_every_file_gets_a_preview(data, mime_type, is_red):
    thumbnails = render_thumbnails(data, mime_type, "file.xyz")
    assert set(thumbnails) == {"128", "512", "1024"}
    red, _, _ = Image.open(io.BytesIO(thumbnails["128"])).convert("RGB").getpixel((2, 2))
    assert (red > 200) is is_red


def test_images_with_absurd_dimensions_are_not_decoded():
    assert clean_image(make_image(size=(10_000, 6_000))) is None


def test_avatars(guest, client):
    staged = guest.post("/api/data/upload/pfp", files={"file": ("me.png", make_image())})
    body = {"pfp_upload_id": staged.json()["pfp_upload_id"]}
    confirmed = guest.post("/api/users/me/pfp", json=body)
    assert confirmed.status_code == 200

    urls = guest.get("/api/users/me").json()["pfp_urls"]
    assert urls == confirmed.json()["pfp_urls"]
    avatar = guest.get(urls["128"])
    assert Image.open(io.BytesIO(avatar.content)).size == (128, 128)
    assert client.get(urls["128"]).status_code == 401
    assert guest.get("/api/data/pfp?hash=../../db/kairo.db&size=128").status_code == 422

    not_an_image = guest.post("/api/data/upload/pfp", files={"file": ("me.png", b"nope")})
    assert not_an_image.status_code == 400


def test_unused_files_are_deleted_and_used_ones_kept(client, guest, rooms, tmp_path):
    container = client.app.state.container
    guest.send(rooms["public"], upload_ids=(guest.upload("used.txt", b"used"),))
    guest.upload("unused.txt", b"unused")

    async def clean_up_two_days_later() -> None:
        async with container.database.engine.begin() as connection:
            past = datetime.now(UTC) - timedelta(days=2)
            for model in (Upload, StagedUpload):
                await connection.execute(update(model).values(created_at=past, updated_at=past))
        async with container.open_services() as services:
            await services.media.delete_unused_files()

    client.portal.call(clean_up_two_days_later)
    stored = {
        path.read_bytes() for path in (tmp_path / "data" / "blobs").rglob("*") if path.is_file()
    }
    assert stored == {b"used"}
