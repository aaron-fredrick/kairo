import io
import zipfile

import pytest
from PIL import Image

from kairo_core.modules.media.images import DOCX_MIME, clean_image, render_thumbnails
from tests.pictures import make_image


def test_animations_survive_cleaning():
    frames = [Image.new("RGB", (10, 10), color) for color in ("red", "green", "blue")]
    for image_format in ("GIF", "WEBP", "PNG"):
        output = io.BytesIO()
        frames[0].save(output, format=image_format, save_all=True, append_images=frames[1:])
        cleaned, _ = clean_image(output.getvalue())
        assert Image.open(io.BytesIO(cleaned)).n_frames == 3, image_format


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
