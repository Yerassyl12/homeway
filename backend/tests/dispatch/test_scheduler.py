import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.dispatch import scheduler, service
from app.identity.models import Role
from app.routing.fake import FakeProvider
from app.routing.provider import RoutingUnavailable
from tests.conftest import FakeClock, LoginAs
from tests.dispatch.conftest import API, DATE, DriverMaker, almaty

pytestmark = pytest.mark.usefixtures("fake_roads")


async def fake(_: AsyncSession) -> FakeProvider:
    return FakeProvider()


async def test_builds_once_at_18_and_once_at_21(  # type: ignore[no-untyped-def]
    client: AsyncClient,
    login_as: LoginAs,
    make_driver: DriverMaker,
    night,
    clock: FakeClock,
    db: AsyncSession,
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    await make_driver("Ержан")
    await night(h, "Алма", ["23:00", "23:00"])

    async def at(hh: int, mm: int = 0, day: int = 28) -> Any:
        clock.now = almaty(day, hh, mm)
        return await scheduler.tick(db, fake)

    assert await at(17, 59) is None
    assert await at(18) == "preliminary"
    assert await at(18, 1) is None
    await client.post(f"{API}/shifts/{DATE}/plans/final", headers=h)  # админ построил заранее
    assert await at(20, 59) is None
    assert await at(21) == "final"  # список стал окончательным — черновик пересобран
    assert await at(21, 1) is None
    plan = (await client.get(f"{API}/shifts/{DATE}/plan", headers=h)).json()
    assert plan["version"] == 2 and plan["status"] == "draft"  # публикует только админ
    assert await at(2, 0, 29) is None
    assert await at(12, 0, 29) is None


async def test_published_plan_is_never_rebuilt(  # type: ignore[no-untyped-def]
    client: AsyncClient,
    login_as: LoginAs,
    make_driver: DriverMaker,
    night,
    clock: FakeClock,
    db: AsyncSession,
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    await make_driver("Ержан")
    await night(h, "Алма", ["23:00"])
    plan = (await client.post(f"{API}/shifts/{DATE}/plans/final", headers=h)).json()
    await client.post(f"{API}/plans/{plan['id']}/publish", headers=h, json={})
    clock.now = almaty(28, 19)
    assert await scheduler.tick(db, fake) is None
    clock.now = almaty(28, 21, 5)
    assert await scheduler.tick(db, fake) is None


async def test_no_orders_no_plan_and_routing_down_is_retried(  # type: ignore[no-untyped-def]
    login_as: LoginAs, make_driver: DriverMaker, night, clock: FakeClock, db: AsyncSession
) -> None:
    clock.now = almaty(28, 21, 5)
    assert await scheduler.tick(db, fake) is None

    class Down(FakeProvider):
        async def matrix(self, *_: Any) -> Any:
            raise RoutingUnavailable()

    async def down(_: AsyncSession) -> FakeProvider:
        return Down()

    _, h = await login_as(Role.COMPANY_ADMIN)
    await make_driver("Ержан")
    await night(h, "Алма", ["23:00"])
    await db.commit()
    clock.now = almaty(28, 21, 6)
    assert await scheduler.tick(db, down) is None
    assert await service.latest(db, scheduler.rules.current_shift(clock.now), "final") is None
    assert await scheduler.tick(db, fake) == "final"


async def test_background_loop_survives_errors_and_stops(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    enough = asyncio.Event()

    async def boom(*_: Any) -> None:
        nonlocal calls
        calls += 1
        if calls >= 3:
            enough.set()
        raise RuntimeError("сбой")

    monkeypatch.setattr(scheduler, "tick", boom)
    monkeypatch.setattr(scheduler, "PERIOD_S", 0)
    monkeypatch.setattr(get_settings(), "dispatch_autorun", True)
    async with scheduler.lifespan(app):
        await asyncio.wait_for(enough.wait(), timeout=5)
    monkeypatch.setattr(get_settings(), "dispatch_autorun", False)
    async with scheduler.lifespan(app):
        pass
