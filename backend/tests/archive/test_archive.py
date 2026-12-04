"""Архив: факт по шагам, отменённые и завершённые админом рейсы, права, Excel, старые фото."""

import io
import time
from datetime import datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.archive import service
from app.directory.models import Employee
from app.identity.models import Role
from app.trips.models import TripRun
from tests.conftest import FakeClock, LoginAs
from tests.dispatch.conftest import API, almaty

pytestmark = pytest.mark.usefixtures("fake_roads")
P = {"from": "2030-11-28", "to": "2030-11-28"}


async def get(client: AsyncClient, h: dict[str, str], url: str, **params: Any) -> Any:
    r = await client.get(f"{API}{url}", headers=h, params={**P, **params})
    assert r.status_code == 200, r.text
    return r.json()


async def q_shift(world: Any) -> Any:
    return (await world[2].shift())["trips"]


async def night_story(world: Any, client: AsyncClient, clock: FakeClock) -> dict[str, Any]:
    """Рейс 1 проехал водитель, во втором никто не вышел (совет применён), третий завершил админ."""
    a, p, _, _, _ = world
    first = await p.trip()
    clock.now = almaty(28, 21, 55)
    await p.drive(first, "depart")
    clock.now = almaty(28, 22, 30)
    await p.press(first["run_id"], "finish")
    second = await p.trip(1)
    await p.drive(second, "arrive")
    clock.now = second_wait = datetime.fromisoformat(second["wait_until"]) + timedelta(minutes=1)
    assert await p.press(second["run_id"], "nobody") is None
    advice = (await client.get(f"{API}/shifts/2030-11-28/recommendations", headers=a.h)).json()
    await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=a.h)
    third = (await q_shift(world))[0]  # совет отдал оставшийся рейс второму водителю
    live = (await client.get(f"{API}/shifts/2030-11-28/live", headers=a.h)).json()
    trip_id = next(r["trip_id"] for r in live["runs"] if r["run_id"] == third["run_id"])
    await client.post(f"{API}/plan-trips/{trip_id}/step", headers=a.h, json={"action": "finish"})
    return {"first": first, "second": second, "third": third, "at": second_wait}


async def test_driver_venue_and_company_see_what_really_happened(
    world: Any, client: AsyncClient, clock: FakeClock, login_as: LoginAs, venue_factory: Any
) -> None:
    a, p, q, venue, _ = world
    story = await night_story(world, client, clock)
    mine = await get(client, p.h, "/me/archive")
    by = {t["run_id"]: t for t in mine}
    first, second = (by[story[k]["run_id"]] for k in ("first", "second"))
    theirs = {t["run_id"]: t for t in await get(client, q.h, "/me/archive")}
    third = theirs[story["third"]["run_id"]]
    assert first["step"] == "done" and not first["by_admin"]
    assert first["heading_at"] and first["finished_at"].startswith("2030-11-28T17:30")
    assert all(x["came"] for x in first["people"]) and first["distance_m"] > 0
    assert second["step"] == "cancelled" and second["label"] == story["second"]["label"]
    assert [x["came"] for x in second["people"]] == [False, False]
    assert second["distance_m"] is None  # рейса больше нет в плане — из снимка
    assert third["step"] == "done" and third["by_admin"]
    assert third["car"] and third["driver_name"] != first["driver_name"]
    assert all(t["driver_name"] == first["driver_name"] for t in mine)
    assert set(theirs).isdisjoint(by)

    whole = await get(client, a.h, f"/venues/{venue.id}/archive")
    assert {t["run_id"] for t in whole} >= set(by) | set(theirs)
    # Рейс попадает в архив, когда его начали или когда время сбора прошло; будущих нет.
    assert all(t["step"] or t["meeting_at"] <= story["at"].isoformat() for t in whole)
    clock.now = almaty(29, 9)
    later = await get(client, a.h, "/archive/trips")
    assert len(later) == 4  # прошло время — все рейсы ночи в архиве, включая отменённый
    assert any(t["step"] is None for t in later)

    s = await get(client, a.h, "/archive/summary")
    assert s["total"]["trips"] == len(later) and s["total"]["cancelled"] == 1
    assert s["total"]["done"] == 2 and s["total"]["not_marked"] == len(later) - 3
    assert s["total"]["people_came"] == 2 and sum(d["trips"] for d in s["drivers"]) == len(later)
    assert s["venues"][0]["name"] == "Алма"
    only = await get(client, a.h, "/archive/trips", driver_id=p_driver(mine))
    assert {t["run_id"] for t in only} >= set(by)

    venue_admin, vh = await login_as(Role.VENUE_ADMIN)
    stranger = await client.get(f"{API}/venues/{venue.id}/archive", headers=vh, params=P)
    assert stranger.status_code == 404
    own = await venue_factory(admins=[venue_admin])
    assert await get(client, vh, f"/venues/{own.id}/archive") == []
    for url in ("/archive/trips", "/archive/summary", "/archive/export.xlsx"):
        assert (await client.get(f"{API}{url}", headers=vh, params=P)).status_code == 403
        assert (await client.get(f"{API}{url}", headers=p.h, params=P)).status_code == 403
    assert (await client.get(f"{API}/me/archive", headers=vh, params=P)).status_code == 403


async def test_future_trips_are_not_in_the_archive_yet(world: Any, client: AsyncClient) -> None:
    a, p, *_ = world
    assert await get(client, a.h, "/archive/trips") == []  # 21:30, ни один рейс не начался
    await p.press((await p.trip())["run_id"], "head")  # выехал раньше времени сбора
    (only,) = await get(client, a.h, "/archive/trips")
    assert only["step"] == "heading"


def p_driver(items: list[dict[str, Any]]) -> str:
    return str(items[0]["driver_id"])


async def test_period_rules(world: Any, client: AsyncClient) -> None:
    a, *_ = world
    for params, code in (
        ({"from": "2030-11-29", "to": "2030-11-28"}, "bad_period"),
        ({"from": "2030-01-01", "to": "2030-04-03"}, "period_too_long"),
    ):
        r = await client.get(f"{API}/archive/trips", headers=a.h, params=params)
        assert (r.status_code, r.json()["error"]["code"]) == (422, code)
    ok = await client.get(
        f"{API}/archive/trips", headers=a.h, params={"from": "2030-01-01", "to": "2030-04-02"}
    )
    assert ok.status_code == 200 and ok.json() == []
    assert (await client.get(f"{API}/archive/trips", headers=a.h)).status_code == 422


async def test_excel(world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession) -> None:
    a, *_ = world
    await night_story(world, client, clock)
    victim = await db.scalar(select(Employee).where(Employee.full_name == "Алма 0"))
    assert victim is not None
    victim.full_name = "=HYPERLINK(1)"
    await db.flush()
    clock.now = almaty(29, 9)
    r = await client.get(f"{API}/archive/export.xlsx", headers=a.h, params=P)
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    book = load_workbook(io.BytesIO(r.content))
    assert book.sheetnames == ["Рейсы", "Люди", "Итоги"]
    trips = list(book["Рейсы"].iter_rows(values_only=True))
    assert trips[0][:3] == ("Дата", "Заведение", "Рейс") and len(trips) > 3
    assert trips[1][0] == "28.11.2030"
    assert {row[10] for row in trips[1:]} >= {"завершён", "никто не вышел", "не отмечен"}
    assert "админ" in {row[14] for row in trips[1:]}
    people = [row for row in book["Люди"].iter_rows(values_only=True)][1:]
    assert "'=HYPERLINK(1)" in {row[1] for row in people}  # не формула
    assert ("Всего",) == next(book["Итоги"].iter_rows(min_row=2, max_col=1, values_only=True))


async def test_a_month_of_exports_is_fast(
    world: Any, client: AsyncClient, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Около 7 000 рейсов за месяц: Excel собирается быстро."""
    from app.archive import excel
    from app.archive.schemas import ArchivePerson, ArchiveTrip

    a, *_ = world
    await night_story(world, client, clock)
    clock.now = almaty(29, 9)
    one = (await get(client, a.h, "/archive/trips"))[0]
    many = [ArchiveTrip(**one) for _ in range(7000)]
    for t in many:
        t.people = [ArchivePerson(**p) for p in one["people"]] * 2
    started = time.perf_counter()
    data = excel.build(many, service.summary(many))
    seconds = time.perf_counter() - started
    assert seconds < 10 and len(data) > 100_000
    print(f"\nExcel на 7000 рейсов: {seconds:.1f} с, {len(data) // 1024} КБ")


async def test_old_spot_photos_are_deleted_after_90_days(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession, storage: Any
) -> None:
    a, p, *_ = world
    first = await p.trip()
    await p.drive(first, "arrive")
    run = await db.scalar(select(TripRun).where(TripRun.photo_key.is_not(None)))
    assert run is not None
    key = run.photo_key
    assert (storage.root / key).exists()
    clock.now = almaty(28, 22) + timedelta(days=90)
    assert await service.forget_old_photos(db, storage) == 0
    clock.now = almaty(28, 22) + timedelta(days=92)
    assert await service.forget_old_photos(db, storage) == 1
    await db.refresh(run)
    assert run.photo_key is None and not (storage.root / key).exists()
    assert run.step == "waiting"  # сам рейс в архиве остаётся
    r = await client.get(f"{API}/runs/{run.id}/photo", headers=a.h)
    assert r.status_code == 404


async def test_photos_are_cleaned_once_a_day(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
) -> None:
    from app.dispatch import scheduler

    calls: list[int] = []

    async def fake(_: AsyncSession, __: Any) -> int:
        calls.append(1)
        return 1

    monkeypatch.setattr(scheduler.archive, "forget_old_photos", fake)
    day = await scheduler.housekeeping(db, None)
    assert await scheduler.housekeeping(db, day) == day and len(calls) == 1
    clock.advance(days=1)
    await scheduler.housekeeping(db, day)
    assert len(calls) == 2
