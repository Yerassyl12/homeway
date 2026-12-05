"""Обновления приложения «по воздуху» (протокол Expo Updates v1) — с нашего сервера, без Expo.

Выпуск = папка updates/<runtime>/<время>/ — результат `npx expo export` + expoConfig.json.
Скрипт выпуска: mobile/scripts/publish-update.sh. Приложение берёт самую новую папку своего runtime.
"""

import hashlib
import json
import mimetypes
import uuid
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Release:
    folder: Path
    runtime: str


def root(setting: str) -> Path:
    path = Path(setting)
    return path if path.is_absolute() else BACKEND_DIR / path


def latest(base: Path, runtime: str) -> Release | None:
    """Самый новый выпуск для этой версии приложения. Имена папок — время выпуска (сортируются)."""
    if "/" in runtime or "\\" in runtime or runtime.startswith("."):
        return None
    folder = base / runtime
    if not folder.is_dir():
        return None
    releases = sorted(p for p in folder.iterdir() if (p / "metadata.json").is_file())
    return Release(releases[-1], runtime) if releases else None


def _asset(release: Release, rel: str, ext: str | None, base_url: str) -> dict[str, Any]:
    data = (release.folder / rel).read_bytes()
    content_type = (
        "application/javascript"
        if ext is None
        else mimetypes.types_map.get(f".{ext}", "application/octet-stream")
    )
    out: dict[str, Any] = {
        "hash": urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("="),
        "key": hashlib.md5(data, usedforsecurity=False).hexdigest(),
        "contentType": content_type,
        "url": f"{base_url}/updates/assets?runtime={release.runtime}"
        f"&release={release.folder.name}&path={rel}",
    }
    if ext is not None:
        out["fileExtension"] = f".{ext}"
    return out


def manifest(release: Release, platform: str, base_url: str) -> dict[str, Any] | None:
    meta = json.loads((release.folder / "metadata.json").read_text())
    files = meta.get("fileMetadata", {}).get(platform)
    if not files:
        return None
    config_file = release.folder / "expoConfig.json"
    expo_client = json.loads(config_file.read_text()) if config_file.is_file() else {}
    # id обязан быть UUID и одинаковым для одного выпуска — берём из хэша папки.
    digest = hashlib.sha256(f"{release.runtime}/{release.folder.name}".encode()).digest()
    created = datetime.fromtimestamp((release.folder / "metadata.json").stat().st_mtime, UTC)
    return {
        "id": str(uuid.UUID(bytes=digest[:16], version=4)),
        "createdAt": created.isoformat().replace("+00:00", "Z"),
        "runtimeVersion": release.runtime,
        "launchAsset": _asset(release, files["bundle"], None, base_url),
        "assets": [_asset(release, a["path"], a["ext"], base_url) for a in files.get("assets", [])],
        "metadata": {},
        "extra": {"expoClient": expo_client},
    }


def asset_file(base: Path, runtime: str, release: str, path: str) -> Path | None:
    """Файл выпуска. Только внутри папки выпуска — никаких «../»."""
    folder = (base / runtime / release).resolve()
    target = (folder / path).resolve()
    if not folder.is_relative_to(base.resolve()) or not target.is_relative_to(folder):
        return None
    return target if target.is_file() else None
