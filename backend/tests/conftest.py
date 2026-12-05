"""Общие фикстуры: тестовая PostgreSQL, транзакция с откатом на каждый тест, HTTP-клиент."""

import asyncio
import itertools
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine

from alembic import command
from app.core import clock as clock_module
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import hash_password
from app.identity.models import Role, User
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PASSWORD = "Test-password-1"
_DEFAULT_HASH = hash_password(DEFAULT_PASSWORD)


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or get_settings().test_database_url
    if not url:
        raise RuntimeError("TEST_DATABASE_URL не задан (см. .env.example)")
    if not url.rstrip("/").endswith("_test"):
        # Защита от случайного запуска тестов на рабочей базе.
        raise RuntimeError(f"Тестовая БД должна оканчиваться на _test, получено: {url}")
    return url


def _run_migrations(url: str) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    url = _test_database_url()
    # env.py вызывает asyncio.run — поэтому миграции в отдельном потоке.
    await asyncio.to_thread(_run_migrations, url)
    eng = create_async_engine(url)
    yield eng
    await eng.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as conn:
        trans = await conn.begin()
        yield conn
        await trans.rollback()


@pytest.fixture
async def db(connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    # commit() внутри кода приложения превращается в SAVEPOINT — всё откатится после теста.
    session = AsyncSession(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    yield session
    await session.close()


@pytest.fixture
def app(db: AsyncSession) -> FastAPI:
    application = create_app()

    async def _get_test_db() -> AsyncIterator[AsyncSession]:
        yield db

    application.dependency_overrides[get_db] = _get_test_db
    return application


def make_client(app: FastAPI, ip: str = "127.0.0.1") -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(ip, 50000)), base_url="http://test")


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with make_client(app) as c:
        yield c


class FakeClock:
    """Управляемые часы: clock.advance(days=31) «перематывает» время для кода приложения."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(clock_module, "utcnow", fake)
    return fake


UserFactory = Callable[..., Awaitable[User]]
_phone_counter = itertools.count(1)


@pytest.fixture
def user_factory(db: AsyncSession) -> UserFactory:
    async def make(
        role: Role = Role.DRIVER,
        *,
        must_change_password: bool = False,
        is_active: bool = True,
        full_name: str | None = None,
        phone: str | None = None,
    ) -> User:
        n = next(_phone_counter)
        user = User(
            phone=phone or f"+7705{n:07d}",
            full_name=full_name or f"Тест {role.value} {n}",
            role=role,
            password_hash=_DEFAULT_HASH,
            must_change_password=must_change_password,
            is_active=is_active,
        )
        db.add(user)
        await db.flush()
        await db.refresh(user)
        return user

    return make


async def login(
    client: AsyncClient, phone: str, password: str = DEFAULT_PASSWORD, **extra: Any
) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/auth/login", json={"phone": phone, "password": password, **extra}
    )
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def bearer(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


LoginAs = Callable[..., Awaitable[tuple[User, dict[str, str]]]]


@pytest.fixture
def login_as(client: AsyncClient, user_factory: UserFactory) -> LoginAs:
    """Создаёт пользователя роли и входит им. Возвращает (пользователь, заголовки)."""

    async def do(role: Role = Role.COMPANY_ADMIN, **kwargs: Any) -> tuple[User, dict[str, str]]:
        user = await user_factory(role, **kwargs)
        return user, bearer(await login(client, user.phone))

    return do


class SentPush:
    """Подставной Google: уведомления в тестах никуда не уходят, а записываются."""

    def __init__(self) -> None:
        from app.notify.fcm import Message

        self.messages: list[Message] = []
        self.dead: set[str] = set()

    async def send(self, message: Any) -> bool:
        self.messages.append(message)
        return message.token not in self.dead


@pytest.fixture(autouse=True)
def sent_push() -> Iterator[SentPush]:
    from app.notify import service

    fake = SentPush()
    service.set_sender(fake)
    yield fake
    service.set_sender(None)
