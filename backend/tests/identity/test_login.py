from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.identity.models import Role
from tests.conftest import DEFAULT_PASSWORD, FakeClock, UserFactory, bearer, login


async def test_login_returns_tokens_profile_and_updates_last_login(
    client: AsyncClient, user_factory: UserFactory, db: AsyncSession
) -> None:
    user = await user_factory(Role.DRIVER)

    data = await login(client, user.phone, device="iPhone 13")

    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 900
    assert data["refresh_token"]
    assert data["must_change_password"] is False
    assert data["user"]["phone"] == user.phone
    assert "password_hash" not in data["user"]
    await db.refresh(user)
    assert user.last_login_at is not None


async def test_login_accepts_phone_in_any_format(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    await user_factory(phone="+77017654321")

    await login(client, "8 (701) 765-43-21")


async def test_wrong_password_and_unknown_phone_get_identical_response(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()

    wrong_pw = await client.post(
        "/api/v1/auth/login", json={"phone": user.phone, "password": "nope-nope"}
    )
    unknown = await client.post(
        "/api/v1/auth/login", json={"phone": "+77000000999", "password": DEFAULT_PASSWORD}
    )
    garbage = await client.post(
        "/api/v1/auth/login", json={"phone": "not-a-phone", "password": DEFAULT_PASSWORD}
    )

    for response in (wrong_pw, unknown, garbage):
        assert response.status_code == 401
        assert response.json() == wrong_pw.json()
    assert wrong_pw.json()["error"]["code"] == "invalid_credentials"


async def test_deactivated_user_cannot_log_in(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory(is_active=False)

    response = await client.post(
        "/api/v1/auth/login", json={"phone": user.phone, "password": DEFAULT_PASSWORD}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_web_login_puts_refresh_token_only_in_httponly_cookie(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory(Role.COMPANY_ADMIN)

    response = await client.post(
        "/api/v1/auth/login",
        json={"phone": user.phone, "password": DEFAULT_PASSWORD, "client": "web"},
    )

    assert response.status_code == 200
    assert response.json()["refresh_token"] is None
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("hw_refresh=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie


async def test_me_requires_valid_token(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    assert (await client.get("/api/v1/me")).status_code == 401
    garbage = await client.get("/api/v1/me", headers={"Authorization": "Bearer garbage"})
    assert garbage.status_code == 401
    assert garbage.json()["error"]["code"] == "unauthorized"

    user = await user_factory()
    clock.advance(minutes=-16)  # токен выпущен 16 минут назад → уже истёк
    expired = await login(client, user.phone)
    clock.advance(minutes=16)
    assert (await client.get("/api/v1/me", headers=bearer(expired))).status_code == 401

    fresh = await login(client, user.phone)
    me = await client.get("/api/v1/me", headers=bearer(fresh))
    assert me.status_code == 200
    assert me.json()["id"] == str(user.id)


async def test_refresh_token_cannot_be_used_as_access_token(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    tokens = await login(client, user.phone)

    response = await client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )

    assert response.status_code == 401


async def test_login_events_are_audited_without_secrets(
    client: AsyncClient, user_factory: UserFactory, db: AsyncSession
) -> None:
    user = await user_factory()
    await client.post("/api/v1/auth/login", json={"phone": user.phone, "password": "wrong-pw"})
    await login(client, user.phone)

    events = (
        await db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == str(user.id)).order_by(AuditEvent.id)
        )
    ).all()
    assert [e.action for e in events] == ["auth.login_failed", "auth.login_succeeded"]
    assert events[0].actor_user_id is None
    assert events[1].actor_user_id == user.id
    assert events[1].ip == "127.0.0.1"
    for e in events:
        assert "wrong-pw" not in str(e.payload)
        assert DEFAULT_PASSWORD not in str(e.payload)


async def test_access_token_lifetime_is_15_minutes(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    clock.advance(minutes=-14)  # выпущен 14 минут назад → ещё действует
    tokens = await login(client, user.phone)
    clock.advance(minutes=14)

    assert (await client.get("/api/v1/me", headers=bearer(tokens))).status_code == 200
    assert timedelta(seconds=tokens["expires_in"]) == timedelta(minutes=15)
