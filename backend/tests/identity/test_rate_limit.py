from fastapi import FastAPI
from httpx import AsyncClient

from tests.conftest import DEFAULT_PASSWORD, FakeClock, UserFactory, make_client


async def _fail(client: AsyncClient, phone: str, times: int) -> None:
    for _ in range(times):
        r = await client.post("/api/v1/auth/login", json={"phone": phone, "password": "bad-pass"})
        assert r.status_code == 401


async def _try_correct(client: AsyncClient, phone: str) -> int:
    r = await client.post("/api/v1/auth/login", json={"phone": phone, "password": DEFAULT_PASSWORD})
    return r.status_code


async def test_sixth_attempt_is_blocked_even_with_correct_password(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    await _fail(client, user.phone, 5)

    r = await client.post(
        "/api/v1/auth/login", json={"phone": user.phone, "password": DEFAULT_PASSWORD}
    )

    assert r.status_code == 429
    error = r.json()["error"]
    assert error["code"] == "too_many_attempts"
    assert 0 < error["details"]["retry_after_seconds"] <= 15 * 60


async def test_block_expires_after_15_minutes(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    await _fail(client, user.phone, 5)
    assert await _try_correct(client, user.phone) == 429

    clock.advance(minutes=15, seconds=1)

    assert await _try_correct(client, user.phone) == 200


async def test_other_ip_is_not_blocked(
    app: FastAPI, client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    await _fail(client, user.phone, 5)

    async with make_client(app, ip="10.1.2.3") as other:
        assert await _try_correct(other, user.phone) == 200


async def test_successful_login_resets_counter(
    client: AsyncClient, user_factory: UserFactory, clock: FakeClock
) -> None:
    user = await user_factory()
    await _fail(client, user.phone, 4)
    assert await _try_correct(client, user.phone) == 200

    await _fail(client, user.phone, 4)
    assert await _try_correct(client, user.phone) == 200


async def test_unknown_phones_are_limited_too(client: AsyncClient, clock: FakeClock) -> None:
    await _fail(client, "+77000001111", 5)

    r = await client.post("/api/v1/auth/login", json={"phone": "+77000001111", "password": "x"})

    assert r.status_code == 429
