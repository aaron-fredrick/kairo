"""Image processing. Everything here blocks, so call it from a worker thread."""

import io
import zipfile

import structlog
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from kairo_core.modules.media.urls import IMAGE_SIZES

logger = structlog.get_logger(__name__)

_FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
_MIME_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}
_MAX_PIXELS = 50_000_000
_MAX_DOCUMENT_IMAGE_BYTES = 50 * 1024 * 1024
_WEBP_QUALITY = 85

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_UNREADABLE = (UnidentifiedImageError, OSError, ValueError, SyntaxError)


def clean_image(data: bytes) -> tuple[bytes, str] | None:
    """Return the image without metadata such as its GPS position, and its MIME type.

    Returns None if the data is not an image that browsers can show.
    """
    try:
        with _open_image(data) as image:
            # Pillow reports JPEGs that embed extra pictures as MPO.
            image_format = "JPEG" if image.format == "MPO" else image.format
            if image_format is None:
                return None
            # GIF cannot carry EXIF, and re-encoding would damage animations.
            if image_format == "GIF":
                return data, _MIME_TYPES["GIF"]
            return _encode_without_metadata(image, image_format), _MIME_TYPES[image_format]
    except _UNREADABLE:
        return None


def render_avatar(data: bytes) -> dict[str, bytes]:
    """Return a centred square WebP per size. Raise ValueError if this is not an image."""
    try:
        with _open_image(data) as image:
            upright = ImageOps.exif_transpose(image).convert("RGB")
    except _UNREADABLE as error:
        raise ValueError("not a readable image") from error
    return {
        label: _to_webp(ImageOps.fit(upright, (size, size), Image.Resampling.LANCZOS))
        for label, size in IMAGE_SIZES.items()
    }


def render_thumbnails(data: bytes, mime_type: str, filename: str) -> dict[str, bytes]:
    """Return a WebP preview per size; files without a preview get a labelled tile."""
    source = _find_preview(data, mime_type) or _draw_tile(filename)
    thumbnails = {}
    for label, size in IMAGE_SIZES.items():
        thumbnail = source.copy()
        thumbnail.thumbnail((size, size), Image.Resampling.LANCZOS)
        thumbnails[label] = _to_webp(thumbnail)
    return thumbnails


def _open_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data), formats=_FORMATS)
    # Checked before decoding: a tiny file can claim dimensions that exhaust memory.
    if image.width * image.height * getattr(image, "n_frames", 1) > _MAX_PIXELS:
        image.close()
        raise ValueError("image dimensions are too large")
    return image


def _encode_without_metadata(image: Image.Image, image_format: str) -> bytes:
    options = {"icc_profile": image.info.get("icc_profile")}
    if image_format == "JPEG":
        options |= {"quality": 95}
    if image_format == "WEBP":
        options |= {"quality": 95}
    if getattr(image, "is_animated", False) and image_format != "JPEG":
        options |= {"save_all": True}
    else:
        # The orientation lives in the metadata being removed, so apply it first.
        image = ImageOps.exif_transpose(image)
    output = io.BytesIO()
    image.save(output, format=image_format, **options)
    return output.getvalue()


def _find_preview(data: bytes, mime_type: str) -> Image.Image | None:
    try:
        if mime_type.startswith("image/"):
            with _open_image(data) as image:
                return ImageOps.exif_transpose(image).convert("RGB")
        if mime_type == PDF_MIME:
            return _render_pdf_page(data)
        if mime_type == DOCX_MIME:
            return _find_docx_image(data)
    except Exception:
        # Damaged documents fail in many ways, and a missing preview is not an error.
        logger.info("preview_unavailable", mime_type=mime_type, exc_info=True)
    return None


def _render_pdf_page(data: bytes) -> Image.Image | None:
    from pdf2image import convert_from_bytes

    pages = convert_from_bytes(data, last_page=1, size=max(IMAGE_SIZES.values()), timeout=30)
    return pages[0].convert("RGB") if pages else None


def _find_docx_image(data: bytes) -> Image.Image | None:
    with zipfile.ZipFile(io.BytesIO(data)) as document:
        for entry in document.infolist():
            is_media = entry.filename.startswith("word/media/") and not entry.is_dir()
            if is_media and entry.file_size <= _MAX_DOCUMENT_IMAGE_BYTES:
                with _open_image(document.read(entry)) as image:
                    return image.convert("RGB")
    return None


def _draw_tile(filename: str) -> Image.Image:
    size = max(IMAGE_SIZES.values())
    label = filename.rpartition(".")[2].upper()[:6] if "." in filename else "FILE"
    tile = Image.new("RGB", (size, size), color=(45, 55, 72))
    ImageDraw.Draw(tile).text(
        (size / 2, size / 2),
        label,
        fill=(160, 174, 192),
        font=ImageFont.load_default(size=size // 6),
        anchor="mm",
    )
    return tile


def _to_webp(image: Image.Image) -> bytes:
    output = io.BytesIO()
    image.save(output, format="WEBP", quality=_WEBP_QUALITY)
    return output.getvalue()
