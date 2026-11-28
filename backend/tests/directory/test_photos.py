import io

import pytest
from PIL import Image

from app.core.errors import DomainError
from app.directory.photos import MAX_BYTES, process_photo

GPS_IFD = 0x8825


def make_image(fmt: str = "JPEG", size: tuple[int, int] = (4000, 3000), mode: str = "RGB") -> bytes:
    img = Image.new(mode, size, "red")
    exif = Image.Exif()
    exif[0x010F] = "Apple"  # производитель
    exif[GPS_IFD] = {1: "N", 2: (43.0, 15.0, 44.0), 3: "E", 4: (76.0, 55.0, 20.0)}
    out = io.BytesIO()
    img.save(out, format=fmt, exif=exif)
    return out.getvalue()


def test_big_photo_with_gps_becomes_small_jpeg_without_exif() -> None:
    source = make_image()
    assert Image.open(io.BytesIO(source)).getexif().get_ifd(GPS_IFD)  # GPS был

    result = process_photo(source)

    img = Image.open(io.BytesIO(result))
    assert img.format == "JPEG"
    assert max(img.size) == 1280
    assert img.size == (1280, 960)
    assert len(img.getexif()) == 0


def test_png_with_transparency_and_webp_are_accepted() -> None:
    for data in (make_image("PNG", (300, 200), "RGBA"), make_image("WEBP", (300, 200))):
        img = Image.open(io.BytesIO(process_photo(data)))
        assert img.mode == "RGB" and img.size == (300, 200)


def test_rotated_phone_photo_is_turned_upright() -> None:
    img = Image.new("RGB", (400, 200), "blue")
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: повернуть на 90°
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)

    result = Image.open(io.BytesIO(process_photo(out.getvalue())))

    assert result.size == (200, 400)


@pytest.mark.parametrize(
    "data",
    [
        b"just text pretending to be a jpg",
        make_image("GIF", (10, 10), "P"),
        make_image()[:200],  # обрезанный файл
    ],
)
def test_not_a_photo(data: bytes) -> None:
    with pytest.raises(DomainError) as exc:
        process_photo(data)

    assert exc.value.code == "invalid_photo"


def test_too_large_file() -> None:
    with pytest.raises(DomainError, match="10 МБ"):
        process_photo(b"\xff" * (MAX_BYTES + 1))
