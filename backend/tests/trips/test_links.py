"""Ссылка персоналу."""

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import Vehicle
from app.identity.models import Role
from app.trips import links
from app.trips.models import TripLink
from tests.conftest import FakeClock, LoginAs, make_client
from tests.dispatch.conftest import API, DATE, almaty
from tests.trips.test_trips_api import jpeg

pytestmark = pytest.mark.usefixtures("fake_roads")


async def share(client: AsyncClient, h: dict[str, str], venue: Any) -> list[dict[str, Any]]:
    r = await client.get(f"{API}/venues/{venue.id}/shifts/{DATE}/trips", headers=h)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def page(client: AsyncClient, url: str) -> dict[str, Any]:
    token = url.rsplit("/", 1)[1]
    r = await client.get(f"{API}/public/trips/{token}")  # без входа
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()  # type: ignore[no-any-return]


async def test_staff_follow_their_car_without_logging_in(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession, storage: Any
) -> None:
    a, p, _, venue, _ = world
    trips = await share(client, a.h, venue)
    assert [t["label"] for t in trips][:2] == ["Алма#1", "Алма#2"]
    url = trips[0]["url"]
    assert url.startswith("http://localhost:5173/t/") and len(url.rsplit("/", 1)[1]) >= 40
    assert (await share(client, a.h, venue))[0]["url"] == url  # ссылка не меняется

    first = await page(client, url)
    assert first["status"] == "planned" and first["people"] == ["Алма 0", "Алма 1"]
    assert first["driver_name"] in ("Ержан", "Самат") and first["driver_phone"].startswith("+7")
    assert first["plate"] and first["car"] == "X" and first["color"] == "y"
    assert first["meeting_at"].startswith("2030-11-28T17:00")
    text = str(first)
    assert "43.2" not in text and "+7707" not in text  # ни адресов, ни телефонов сотрудников

    car = await db.scalar(select(Vehicle).where(Vehicle.plate == first["plate"].replace(" ", "")))
    t = await p.trip()
    await p.drive(t, "arrive")
    seen = await page(client, url)
    assert seen["status"] == "waiting" and seen["has_photo"]
    token = url.rsplit("/", 1)[1]
    assert (await client.get(f"{API}/public/trips/{token}/spot")).status_code == 200
    assert (await client.get(f"{API}/public/trips/{token}/car")).status_code == 404  # нет фото
    if car is not None:
        car.photo_key = await storage.save(jpeg(), suffix="jpg")
        await db.flush()
        assert (await client.get(f"{API}/public/trips/{token}/car")).status_code == 200
    assert (await client.get(f"{API}/public/trips/{token}/other")).status_code == 404

    await p.press(t["run_id"], "depart", came=[s["item_id"] for s in t["stops"]])
    assert (await page(client, url))["status"] == "driving"
    await p.press(t["run_id"], "finish")
    done = await page(client, url)
    assert done == {**done, "status": "done", "driver_name": None, "driver_phone": None}
    assert done["plate"] is None and done["people"] == []
    assert (await client.get(f"{API}/public/trips/{token}/spot")).status_code == 404

    clock.now = almaty(29, 20, 1)  # конец смены 08:00 + 12 часов
    assert (await client.get(f"{API}/public/trips/{token}")).status_code == 404


async def test_same_link_after_the_plan_changes(world: Any, client: AsyncClient) -> None:
    a, _, _, venue, _ = world
    url = (await share(client, a.h, venue))[0]["url"]
    before = (await page(client, url))["driver_name"]
    await a.open()
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=a.who(a.other("Алма#1")))
    await a.publish()
    assert (await share(client, a.h, venue))[0]["url"] == url
    assert (await page(client, url))["driver_name"] not in (before, None)
    await a.open()
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=None)
    await a.publish()
    nobody = await page(client, url)
    assert nobody["status"] == "planned" and nobody["driver_name"] is None
    await a.open()
    await a.do("delete", trip_id=a.trip("Алма#1")["id"])
    await a.publish()
    assert (await page(client, url))["status"] == "removed"


async def test_made_up_links_and_rights(
    world: Any, client: AsyncClient, login_as: LoginAs, venue_factory: Any
) -> None:
    a, p, _, venue, _ = world
    for token in ("x", "a" * 43, "a" * 500):
        assert (await client.get(f"{API}/public/trips/{token}")).status_code == 404
    _, admin2 = await login_as(Role.VENUE_ADMIN)
    assert (
        await client.get(f"{API}/venues/{venue.id}/shifts/{DATE}/trips", headers=admin2)
    ).status_code == 404
    assert (
        await client.get(f"{API}/venues/{venue.id}/shifts/{DATE}/trips", headers=p.h)
    ).status_code == 403
    mine, own = await login_as(Role.VENUE_ADMIN)
    other = await venue_factory(admins=[mine])
    assert await share(client, own, other) == []
    trip = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()["runs"][0]["trip_id"]
    r = await client.get(f"{API}/plan-trips/{trip}/link", headers=a.h)
    assert r.json()["url"] == (await share(client, a.h, venue))[0]["url"]
    assert (await client.get(f"{API}/plan-trips/{trip}/link", headers=own)).status_code == 403
    ghost = await client.get(f"{API}/plan-trips/{uuid.uuid4()}/link", headers=a.h)
    assert ghost.status_code == 404


async def test_no_plan_no_trips(client: AsyncClient, login_as: LoginAs, venue_factory: Any) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    v = await venue_factory()
    assert await share(client, h, v) == []


async def test_guessing_is_throttled(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch, db: AsyncSession
) -> None:
    monkeypatch.setattr(links, "LIMIT", 3)
    monkeypatch.setattr(links, "_hits", {})
    async with make_client(app, ip="10.0.0.9") as c:
        codes = [(await c.get(f"{API}/public/trips/t{i}")).status_code for i in range(5)]
    assert codes == [404, 404, 404, 429, 429]
    async with make_client(app, ip="10.0.0.10") as c:
        assert (await c.get(f"{API}/public/trips/t")).status_code == 404  # другой адрес — можно
    assert await db.scalar(select(TripLink)) is None


async def test_car_on_the_map_and_minutes_to_arrive(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    from datetime import timedelta

    from tests.trips.test_gps import point, send

    a, p, _, venue, _ = world
    url = (await share(client, a.h, venue))[0]["url"]
    assert (await page(client, url))["car_lat"] is None  # смена не начата — машины нет
    t = await p.trip()
    await p.press(t["run_id"], "head")
    clock.now += timedelta(seconds=20)
    far = point(clock.now, 43.30, 76.90)  # ~6–7 км до точки забора
    await send(client, p.h, far, sent=clock.now)
    seen = await page(client, url)
    assert (seen["car_lat"], seen["car_lon"]) == (43.3, 76.9) and seen["car_seen_s"] == 0
    assert 5 <= seen["eta_min"] <= 30
    clock.now += timedelta(minutes=3)  # GPS замолчал — машину не показываем
    stale = await page(client, url)
    assert stale["car_lat"] is None and stale["eta_min"] is None
    await send(client, p.h, point(clock.now, 43.2401, 76.9101), sent=clock.now)
    await p.press(t["run_id"], "arrive")
    there = await page(client, url)
    assert there["car_lat"] is not None and there["eta_min"] is None  # на месте — «через» не нужно


async def test_venue_admin_sees_cars_of_running_trips(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    from datetime import timedelta

    from tests.trips.test_gps import point, send

    a, p, _, venue, _ = world
    assert all(t["car_lat"] is None for t in await share(client, a.h, venue))
    t = await p.trip()
    await p.press(t["run_id"], "head")
    clock.now += timedelta(seconds=10)
    await send(client, p.h, point(clock.now, 43.27, 76.93), sent=clock.now)
    cars = [(x["car_lat"], x["car_lon"]) for x in await share(client, a.h, venue)]
    assert (43.27, 76.93) in cars and cars.count((None, None)) == len(cars) - 1
