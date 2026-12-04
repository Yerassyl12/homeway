import pytest
from httpx import AsyncClient

from app.core.config import get_settings


async def test_app_version_without_login(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await client.get("/api/v1/app/version")).json() == {
        "android_version_code": 0,
        "android_apk_url": "",
    }
    monkeypatch.setattr(get_settings(), "android_version_code", 7)
    monkeypatch.setattr(get_settings(), "android_apk_url", "https://x/homeway-7.apk")
    got = (await client.get("/api/v1/app/version")).json()
    assert got == {"android_version_code": 7, "android_apk_url": "https://x/homeway-7.apk"}
