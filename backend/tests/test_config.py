import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app import main
from app.core.config import Settings
from tests.conftest import make_client

URL = "postgresql+asyncpg://u:strong@db/homeway"
DEV = "dev-only-secret-change-me-in-production-0123456789"


def make(env: str, url: str, secret: str) -> Settings:
    return Settings.model_validate({"environment": env, "database_url": url, "jwt_secret": secret})


@pytest.mark.parametrize(
    ("url", "secret"),
    [
        (URL, DEV),
        (URL, "short-secret-1234"),
        (URL.replace("strong", "homeway_dev_password"), "x" * 40),
    ],
)
def test_production_refuses_dev_secrets(url: str, secret: str) -> None:
    with pytest.raises(ValidationError):
        make("production", url, secret)
    make("development", url, secret)


def test_production_accepts_own_secrets() -> None:
    assert make("production", URL, "x" * 40).cookies_secure


async def test_docs_hidden_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "get_settings", lambda: make("production", URL, "x" * 40))
    c: AsyncClient
    async with make_client(main.create_app()) as c:
        assert (await c.get("/docs")).status_code == 404
        assert (await c.get("/openapi.json")).status_code == 404
