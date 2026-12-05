"""Обновления по воздуху: последний выпуск, «нет обновлений», файлы только из папки выпуска."""

import hashlib
import json
from base64 import urlsafe_b64encode
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import get_settings

API = "/api/v1"
H = {"expo-platform": "android", "expo-runtime-version": "1.0.0", "expo-protocol-version": "1"}


def release(base: Path, name: str, bundle: bytes) -> None:
    folder = base / "1.0.0" / name
    (folder / "_expo").mkdir(parents=True)
    (folder / "assets").mkdir()
    (folder / "_expo" / "entry.hbc").write_bytes(bundle)
    (folder / "assets" / "abc").write_bytes(b"png-bytes")
    meta = {
        "fileMetadata": {
            "android": {
                "bundle": "_expo/entry.hbc",
                "assets": [{"path": "assets/abc", "ext": "png"}],
            }
        }
    }
    (folder / "metadata.json").write_text(json.dumps(meta))
    (folder / "expoConfig.json").write_text(json.dumps({"name": "HomeWay"}))


@pytest.fixture
def updates(tmp_path: Path) -> Path:
    s = get_settings()
    old, s.updates_dir = s.updates_dir, str(tmp_path)
    yield tmp_path  # type: ignore[misc]
    s.updates_dir = old


async def test_no_release_means_no_update(client: AsyncClient, updates: Path) -> None:
    r = await client.get(f"{API}/updates/manifest", headers=H)
    assert r.status_code == 204 and r.headers["expo-protocol-version"] == "1"
    ios = {**H, "expo-platform": "ios"}
    release(updates, "20301201T000000Z", b"js")
    assert (await client.get(f"{API}/updates/manifest", headers=ios)).status_code == 204
    other = {**H, "expo-runtime-version": "../1.0.0"}
    assert (await client.get(f"{API}/updates/manifest", headers=other)).status_code == 204


async def test_latest_release_and_its_files(client: AsyncClient, updates: Path) -> None:
    release(updates, "20301201T000000Z", b"old")
    release(updates, "20301202T000000Z", b"new-js")
    r = await client.get(f"{API}/updates/manifest", headers=H)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/expo+json")
    assert r.headers["cache-control"] == "private, max-age=0"
    m = r.json()
    assert m["runtimeVersion"] == "1.0.0" and m["extra"]["expoClient"] == {"name": "HomeWay"}
    sha = urlsafe_b64encode(hashlib.sha256(b"new-js").digest()).decode().rstrip("=")
    assert m["launchAsset"]["hash"] == sha
    assert m["launchAsset"]["contentType"] == "application/javascript"
    assert m["assets"][0]["fileExtension"] == ".png"
    again = (await client.get(f"{API}/updates/manifest", headers=H)).json()
    assert again["id"] == m["id"]  # один выпуск — один id

    url = m["launchAsset"]["url"].split("/api/v1", 1)[1]
    got = await client.get(f"{API}{url}")
    assert got.status_code == 200 and got.content == b"new-js"
    for bad in ("../../etc/passwd", "../20301201T000000Z/_expo/entry.hbc", "nope"):
        q = f"{API}/updates/assets?runtime=1.0.0&release=20301202T000000Z&path={bad}"
        assert (await client.get(q)).status_code == 404
    q = f"{API}/updates/assets?runtime=..&release=..&path=etc/passwd"
    assert (await client.get(q)).status_code == 404
