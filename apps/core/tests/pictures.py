import io

from PIL import Image


def make_image(image_format: str = "PNG", size: tuple[int, int] = (40, 20), **options) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size, "red").save(output, format=image_format, **options)
    return output.getvalue()
