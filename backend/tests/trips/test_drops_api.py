"""Высадка без кнопки через API: точки GPS → человек высажен → рейс закрыт сам."""

from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.trips import drops
from tests.conftest import FakeClock
from tests.dispatch.conftest import API, DATE, almaty
from tests.trips.test_gps import point, send

pytestmark = pytest.mark.usefixtures("fake_roads")


async def ride(
    client: AsyncClient, p: Any, clock: FakeClock, path: list[tuple[float, float, int]]
) -> None:
    """Машина: (широта, долгота, сколько секунд стоять/ехать) — точка раз в 10 с."""
    for lat, lon, seconds in path:
        for _ in range(max(1, seconds // 10)):
            clock.now += timedelta(seconds=10)
            await send(client, p.h, point(clock.now, lat, lon), sent=clock.now)


async def start(p: Any, clock: FakeClock) -> dict[str, Any]:
    t = await p.trip()
    clock.now = almaty(28, 21, 55)
    await p.drive(t, "depart")
    return await p.trip()


async def test_everyone_dropped_by_gps_trip_closes_itself(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    a, p, *_ = world
    t = await start(p, clock)
    homes = [(s["point"]["lat"], s["point"]["lon"]) for s in t["stops"]]
    path: list[tuple[float, float, int]] = []
    for lat, lon in homes:
        path += [(lat - 0.01, lon, 10), (lat, lon, 30), (lat + 0.01, lon, 10)]
    await ride(client, p, clock, path)
    done = await p.trip()
    assert done["step"] == "done"
    assert all(s["drop_source"] == "gps" and s["dropped_at"] for s in done["stops"])
    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    run = next(r for r in live["runs"] if r["run_id"] == t["run_id"])
    assert {x["drop_source"] for x in run["people"]} == {"gps"}


async def test_next_trip_closes_forgotten_one_and_the_spare_button(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    a, p, *_ = world
    t = await start(p, clock)
    second = await p.trip(1)
    clock.now = almaty(28, 23, 50)
    await p.press(second["run_id"], "head")  # забыл закрыть первый — закрылся сам
    first = await p.trip(0)
    assert first["step"] == "done" and {s["drop_source"] for s in first["stops"]} == {"unconfirmed"}
    assert all(s["dropped_at"] is None for s in first["stops"])
    await p.drive(second, "depart", start="arrive")
    assert await p.press(second["run_id"], "finish") is None  # запасная кнопка: довёз сам
    assert {s["drop_source"] for s in (await p.trip(1))["stops"]} == {"driver"}

    # Админ исправляет «не подтверждено» → высажен
    item = first["stops"][0]["item_id"]
    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    trip_id = next(r["trip_id"] for r in live["runs"] if r["run_id"] == t["run_id"])
    url = f"{API}/plan-trips/{trip_id}/people/{item}/drop"
    assert (await client.post(url, headers=a.h, json={"dropped": True})).status_code == 204
    assert (await p.trip(0))["stops"][0]["drop_source"] == "admin"
    assert (await client.post(url, headers=p.h, json={"dropped": True})).status_code == 403
    bad = f"{API}/plan-trips/{trip_id}/people/{trip_id}/drop"
    assert (await client.post(bad, headers=a.h, json={"dropped": True})).status_code == 404


async def test_trip_closes_by_time_when_gps_saw_nothing(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    _, p, *_ = world
    t = await start(p, clock)
    clock.now = almaty(28, 22, 25)  # плановый конец + меньше 30 минут — ещё ждём
    assert await drops.close_forgotten(db) == 0
    clock.now = almaty(29, 1)
    assert await drops.close_forgotten(db) == 1
    done = await p.trip(0)
    assert done["run_id"] == t["run_id"] and done["step"] == "done"
    assert {s["drop_source"] for s in done["stops"]} == {"unconfirmed"}
