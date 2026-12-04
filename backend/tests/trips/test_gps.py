"""GPS: только во время смены, без дублей, «GPS пропал», где машины сейчас."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.identity.models import Role
from app.trips.models import GpsPoint
from tests.conftest import FakeClock, LoginAs
from tests.dispatch.conftest import API, DATE, almaty

pytestmark = pytest.mark.usefixtures("fake_roads")
HOME = (43.25, 76.92)


def point(at: datetime, lat: float = HOME[0], lon: float = HOME[1], **kw: Any) -> dict[str, Any]:
    return {"at": at.isoformat(), "lat": lat, "lon": lon, **kw}


async def send(
    client: AsyncClient, h: dict[str, str], *points: dict[str, Any], sent: datetime
) -> dict[str, int]:
    body = {"sent_at": sent.isoformat(), "points": list(points)}
    r = await client.post(f"{API}/me/gps", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def count(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(GpsPoint)) or 0


async def test_points_only_during_the_shift(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    _, p, q, _, _ = world
    now = clock.now  # 21:30
    before = await send(client, p.h, point(now - timedelta(minutes=5)), sent=now)
    assert before == {"received": 1, "kept": 0}  # до «Еду на точку» — не храним
    trips = (await p.shift())["trips"]
    await p.press(trips[0]["run_id"], "head")
    t1 = now + timedelta(seconds=10)
    clock.now = t1
    points = [point(t1 - timedelta(seconds=s)) for s in (0, 15)]
    assert await send(client, p.h, *points, sent=t1) == {
        "received": 2,
        "kept": 1,
    }  # 15 с назад — до «Еду»
    again = await send(client, p.h, point(t1), sent=t1)  # повтор пачки — без дубля
    assert again["kept"] == 1 and await count(db) == 1
    far = point(t1 + timedelta(seconds=1), 55.75, 37.61)  # не Алматы
    rough = point(t1 + timedelta(seconds=2), accuracy_m=900)
    assert (await send(client, p.h, far, rough, sent=t1))["kept"] == 0

    await p.drive(trips[0], start="arrive")  # завершил первый — но впереди ещё рейсы: смена идёт
    between = clock.now + timedelta(minutes=20)
    clock.now = between
    assert (await send(client, p.h, point(between), sent=between))["kept"] == 1
    for t in trips[1:]:
        await p.drive(t)
    end = clock.now
    late = [point(end + timedelta(minutes=1)), point(end + timedelta(minutes=10))]
    clock.now = end + timedelta(minutes=10)
    assert (await send(client, p.h, *late, sent=clock.now))["kept"] == 1  # 2 минуты после — да

    other = await send(client, q.h, point(t1 + timedelta(seconds=3)), sent=t1)
    assert other["kept"] == 0  # второй водитель смену не начинал


async def test_wrong_phone_clock(world: Any, client: AsyncClient, clock: FakeClock) -> None:
    _, p, *_ = world
    await p.press((await p.trip())["run_id"], "head")
    clock.now += timedelta(minutes=1)
    ahead = clock.now + timedelta(hours=3)  # часы телефона спешат на 3 часа
    got = await send(client, p.h, point(ahead), sent=ahead)
    assert got["kept"] == 1


async def test_positions_and_gps_lost(
    world: Any, client: AsyncClient, clock: FakeClock, login_as: LoginAs
) -> None:
    a, p, *_ = world
    run = (await p.trip())["run_id"]
    await p.press(run, "head")
    clock.now += timedelta(seconds=30)
    await send(client, p.h, point(clock.now), sent=clock.now)
    (pos,) = (await client.get(f"{API}/shifts/{DATE}/positions", headers=a.h)).json()
    assert pos["on_shift"] and pos["age_s"] == 0 and pos["lat"] == HOME[0]

    def gps_alerts(live: dict[str, Any]) -> list[str]:
        return [x["text"] for x in live["alerts"] if x["kind"] == "gps"]

    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    assert gps_alerts(live) == []
    clock.now += timedelta(minutes=3)
    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    (text,) = gps_alerts(live)
    assert "GPS пропал 3 мин назад" in text
    _, vh = await login_as(Role.VENUE_ADMIN)
    assert (await client.get(f"{API}/shifts/{DATE}/positions", headers=vh)).status_code == 403
    r = await client.post(
        f"{API}/me/gps", headers=a.h, json={"sent_at": clock.now.isoformat(), "points": []}
    )
    assert r.status_code == 403


async def test_no_points_at_all_is_lost_too(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    a, p, *_ = world
    await p.press((await p.trip())["run_id"], "head")
    clock.now = almaty(28, 21, 33)
    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    assert any(x["kind"] == "gps" for x in live["alerts"])


async def test_bad_batches(world: Any, client: AsyncClient, clock: FakeClock) -> None:
    _, p, *_ = world
    now = clock.now.isoformat()
    for body in (
        {"sent_at": now, "points": []},
        {"sent_at": now, "points": [{"at": now, "lat": 91, "lon": 0}]},
        {"sent_at": now, "points": [{"at": "2030-11-28T10:00:00", "lat": 43, "lon": 76}]},
        {"sent_at": now, "points": [point(clock.now)] * 501},
    ):
        assert (await client.post(f"{API}/me/gps", headers=p.h, json=body)).status_code == 422


async def test_km_by_track_and_late_by_position(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    from app.trips import gps

    a, p, *_ = world
    t = await p.trip()
    await p.press(t["run_id"], "head")
    # Машина далеко (~25 км) — к 21:55 не успеет: опоздание видно сразу, по месту машины.
    clock.now += timedelta(seconds=10)
    await send(client, p.h, point(clock.now, 43.45, 76.95), sent=clock.now)
    live = (await client.get(f"{API}/shifts/{DATE}/live", headers=a.h)).json()
    assert any("опоздает к точке примерно на" in x["text"] for x in live["alerts"])
    # Едет на север 10 точками по ~111 м; один скачок GPS на 50 км — не считается.
    for i in range(10):
        clock.now += timedelta(seconds=10)
        await send(client, p.h, point(clock.now, 43.25 + i * 0.001), sent=clock.now)
    clock.now += timedelta(seconds=1)
    await send(client, p.h, point(clock.now, 43.70), sent=clock.now)
    clock.now += timedelta(seconds=10)
    await send(client, p.h, point(clock.now, 43.259), sent=clock.now)
    await p.drive(t, start="arrive")
    clock.now = almaty(29, 9)
    trips = (
        await client.get(f"{API}/archive/trips", headers=a.h, params={"from": DATE, "to": DATE})
    ).json()
    mine = next(x for x in trips if x["run_id"] == t["run_id"])
    assert mine["track_m"] is not None and 900 <= mine["track_m"] - 0 <= 26_000
    assert gps.length_m([]) is None


async def test_old_tracks_are_deleted_but_km_stay(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    from app.trips import gps
    from app.trips.models import TripRun

    _, p, *_ = world
    t = await p.trip()
    await p.press(t["run_id"], "head")
    for i in range(3):
        clock.now += timedelta(seconds=10)
        await send(client, p.h, point(clock.now, 43.25 + i * 0.001), sent=clock.now)
    await p.drive(t, start="arrive")
    clock.now = almaty(28, 22) + timedelta(days=90)
    assert await gps.forget_old_points(db) == 0
    clock.now = almaty(28, 22) + timedelta(days=92)
    assert await gps.forget_old_points(db) == 3
    run = await db.scalar(select(TripRun).where(TripRun.step == "done"))
    assert run is not None and run.track_m is not None and 200 <= run.track_m <= 250
    assert await count(db) == 0
