from httpx import AsyncClient

from tests.conftest import DEFAULT_PASSWORD, FakeClock, UserFactory, bearer, login


async def _refresh(client: AsyncClient, token: str) -> tuple[int, dict]:  # type: ignore[type-arg]
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    return r.status_code, r.json()


async def test_refresh_rotates_token_and_old_one_stops_working(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    first = await login(client, user.phone)

    status, second = await _refresh(client, first["refresh_token"])
    assert status == 200
    assert second["refresh_token"] != first["refresh_token"]
    assert (await client.get("/api/v1/me", headers=bearer(second))).status_code == 200

    status, _ = await _refresh(client, first["refresh_token"])
    assert status == 401


async def test_reusing_revoked_refresh_token_kills_all_sessions(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    phone = await login(client, user.phone, device="телефон")
    tablet = await login(client, user.phone, device="планшет")
    _, rotated = await _refresh(client, phone["refresh_token"])

    status, body = await _refresh(client, phone["refresh_token"])  # повтор = подозрение на кражу
    assert status == 401
    assert body["error"]["message"] == "Сессия завершена. Войдите снова"

    assert (await _refresh(client, rotated["refresh_token"]))[0] == 401
    assert (await _refresh(client, tablet["refresh_token"]))[0] == 401


async def test_driver_stays_logged_in_29_days_but_not_31(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    tokens = await login(client, user.phone)

    clock.advance(days=29)
    status, tokens = await _refresh(client, tokens["refresh_token"])
    assert status == 200  # каждый refresh продлевает сессию ещё на 30 дней

    clock.advance(days=31)
    status, body = await _refresh(client, tokens["refresh_token"])
    assert status == 401
    assert body["error"]["message"] == "Сессия истекла. Войдите снова"


async def test_logout_revokes_only_this_device(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    phone = await login(client, user.phone)
    tablet = await login(client, user.phone)

    response = await client.post(
        "/api/v1/auth/logout", json={"refresh_token": phone["refresh_token"]}
    )
    assert response.status_code == 204

    assert (await _refresh(client, phone["refresh_token"]))[0] == 401
    assert (await _refresh(client, tablet["refresh_token"]))[0] == 200


async def test_logout_without_token_is_harmless(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (
        await client.post("/api/v1/auth/logout", json={"refresh_token": "unknown"})
    ).status_code == 204


async def test_refresh_without_token_is_unauthorized(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_web_refresh_and_logout_use_cookie(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    user = await user_factory()
    await client.post(
        "/api/v1/auth/login",
        json={"phone": user.phone, "password": DEFAULT_PASSWORD, "client": "web"},
    )
    first_cookie = client.cookies.get("hw_refresh")
    assert first_cookie

    refreshed = await client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] is None
    assert client.cookies.get("hw_refresh") != first_cookie

    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert client.cookies.get("hw_refresh") is None
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_reusing_logged_out_token_does_not_kill_other_sessions(
    client: AsyncClient, user_factory: UserFactory
) -> None:
    """Старое устройство после выхода — не кража: отказ, но другие сессии живы."""
    user = await user_factory()
    old_phone = await login(client, user.phone)
    new_phone = await login(client, user.phone)
    await client.post("/api/v1/auth/logout", json={"refresh_token": old_phone["refresh_token"]})

    assert (await _refresh(client, old_phone["refresh_token"]))[0] == 401
    assert (await _refresh(client, new_phone["refresh_token"]))[0] == 200
