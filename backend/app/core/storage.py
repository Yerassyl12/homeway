"""Хранилище загруженных файлов.

Сейчас — папка на сервере. Интерфейс Storage позволит позже перейти на S3-совместимое
хранилище, не меняя код модулей. Ключи генерирует только сервер: имя файла от пользователя
никогда не попадает в путь.
"""

import asyncio
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[2]
_KEY_RE = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{2,5}$")


class Storage(Protocol):
    async def save(self, data: bytes, *, suffix: str) -> str: ...
    async def read(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...


def _check_key(key: str) -> str:
    if not _KEY_RE.fullmatch(key):
        raise ValueError(f"недопустимый ключ файла: {key!r}")
    return key


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / _check_key(key)

    async def save(self, data: bytes, *, suffix: str) -> str:
        key = _check_key(f"{secrets.token_hex(16)}.{suffix}")
        path = self._path(key)

        def write() -> None:
            self.root.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(write)
        return key

    async def read(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)


@lru_cache
def get_storage() -> Storage:
    root = Path(get_settings().uploads_dir)
    return LocalStorage(root if root.is_absolute() else BACKEND_DIR / root)
