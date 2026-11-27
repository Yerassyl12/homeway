from httpx import AsyncClient

from app.identity.models import Role
from tests.conftest import DEFAULT_PASSWORD, UserFactory, bearer, login

NEW_PASSWORD = "Brand-new-pass-2"


async def _change(client: AsyncClient, headers: dict[str, str], current: str, new: str) -> dict:  # type: ignore[type-arg]
    r = await client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": current, "new_password": new},
    )
    return {"status": r.status_code, **r.json()}


async def test_temporary_password_allows_only_me_and_change_password(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN, must_change_password=True)
    tokens = await login(client, admin.phone)
    assert tokens["must_change_password"] is True
    headers = bearer(tokens)

    assert (await client.get("/api/v1/me", headers=headers)).status_code == 200
    blocked = await client.get("/api/v1/users", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "password_change_required"

    result = await _change(client, headers, DEFAULT_PASSWORD, NEW_PASSWORD)
    assert result["status"] == 200
    assert result["must_change_password"] is False
    assert (await client.get("/api/v1/users", headers=headers)).status_code == 200


async def test_after_change_old_password_fails_and_other_devices_are_logged_out(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    this_device = await login(client, user.phone)
    other_device = await login(client, user.phone)

    await _change(client, bearer(this_device), DEFAULT_PASSWORD, NEW_PASSWORD)

    old = await client.post(
        "/api/v1/auth/login", json={"phone": user.phone, "password": DEFAULT_PASSWORD}
    )
    assert old.status_code == 401
    await login(client, user.phone, NEW_PASSWORD)

    other = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": other_device["refresh_token"]}
    )
    assert other.status_code == 401
    this = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": this_device["refresh_token"]}
    )
    assert this.status_code == 200


async def test_change_password_validation(client: AsyncClient, user_factory: UserFactory) -> None:
    user = await user_factory()
    headers = bearer(await login(client, user.phone))

    short = await _change(client, headers, DEFAULT_PASSWORD, "short")
    assert short["status"] == 422
    assert short["error"]["details"][0]["field"] == "new_password"

    same = await _change(client, headers, DEFAULT_PASSWORD, DEFAULT_PASSWORD)
    assert same["status"] == 400
    assert same["error"]["code"] == "password_unchanged"

    wrong = await _change(client, headers, "not-my-password", NEW_PASSWORD)
    assert wrong["status"] == 400
    assert wrong["error"]["code"] == "invalid_current_password"


async def test_change_password_requires_login(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/auth/change-password", json={"current_password": "a", "new_password": NEW_PASSWORD}
    )
    assert r.status_code == 401
