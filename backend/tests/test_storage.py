from pathlib import Path

import pytest

from app.core.storage import LocalStorage


async def test_save_read_delete(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "uploads")

    key = await storage.save(b"jpeg-bytes", suffix="jpg")

    assert key.endswith(".jpg") and len(key) == 36
    assert await storage.read(key) == b"jpeg-bytes"
    await storage.delete(key)
    await storage.delete(key)  # повторное удаление — не ошибка
    assert not (tmp_path / "uploads" / key).exists()


@pytest.mark.parametrize(
    "key", ["../../etc/passwd", "/etc/passwd", "photo.jpg", "a" * 32 + ".jpg/../x", ""]
)
async def test_user_controlled_paths_are_impossible(tmp_path: Path, key: str) -> None:
    storage = LocalStorage(tmp_path)

    with pytest.raises(ValueError):
        await storage.read(key)
    with pytest.raises(ValueError):
        await storage.delete(key)


async def test_suffix_cannot_inject_a_path(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        await LocalStorage(tmp_path).save(b"x", suffix="jpg/../../x")
