"""Фото машины: проверка, уменьшение до 1280 px, JPEG без EXIF (в EXIF бывает GPS)."""

import io

from fastapi import status
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from app.core.errors import DomainError

register_heif_opener()

MAX_BYTES = 10 * 1024 * 1024
MAX_SIDE = 1280
ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP", "HEIF"})
# Защита от «бомб»: картинка в пару килобайт, которая распаковывается в гигабайты.
Image.MAX_IMAGE_PIXELS = 60_000_000


def invalid_photo(message: str) -> DomainError:
    return DomainError("invalid_photo", message, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


def process_photo(data: bytes) -> bytes:
    if len(data) > MAX_BYTES:
        raise invalid_photo("Фото больше 10 МБ")
    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ALLOWED_FORMATS:
                raise invalid_photo("Нужно фото в формате JPEG, PNG, WebP или HEIC")
            img.load()
            upright = ImageOps.exif_transpose(img)  # снятое «боком» — повернуть по EXIF
            rgb = upright.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise invalid_photo("Это не фото или файл повреждён") from exc

    rgb.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    # Новый файл без exif=...: метаданные (включая GPS) не переносятся.
    rgb.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()
