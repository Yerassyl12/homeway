"""Ход рейса через API: нажатия, фото, изменение плана, админ."""

import io
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.core.storage import LocalStorage, get_storage
from app.identity.models import Role
from app.routing.deps import get_routing
from app.routing.provider import RoutingUnavailable
from app.trips.models import TripEvent, TripRun
from tests.conftest import FakeClock, LoginAs, bearer, login
from tests.dispatch.conftest import API, DATE, DriverMaker, almaty
from tests.dispatch.test_drafts_api import Admin, build, code

S = f"{API}/shifts/{DATE}"
pytestmark = pytest.mark.usefixtures("fake_roads")


def jpeg() -> bytes:
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (43.0, 15.0, 44.0)}
    Image.new("RGB", (2000, 1500), "blue").save(out, format="JPEG", exif=exif)
    return out.getvalue()


class Phone:
    """Телефон водителя."""

    def __init__(self, client: AsyncClient, clock: FakeClock, h: dict[str, str]) -> None:
        self.c, self.clock, self.h = client, clock, h

    async def shift(self) -> dict[str, Any]:
        r = await self.c.get(f"{API}/me/shift/{DATE}", headers=self.h)
        assert r.status_code == 200, r.text
        return r.json()  # type: ignore[no-any-return]

    async def trip(self, i: int = 0) -> dict[str, Any]:
        return (await self.shift())["trips"][i]  # type: ignore[no-any-return]

    def event(self, run: str, kind: str, at: datetime | None = None, **kw: Any) -> dict[str, Any]:
        moment = (at or self.clock.now).isoformat()
        return {"id": str(uuid.uuid4()), "run_id": run, "kind": kind, "at": moment, **kw}

    async def send(
        self, *events: dict[str, Any], sent: datetime | None = None
    ) -> list[dict[str, Any]]:
        body = {"sent_at": (sent or self.clock.now).isoformat(), "events": list(events)}
        r = await self.c.post(f"{API}/me/trip-events", headers=self.h, json=body)
        assert r.status_code == 200, r.text
        return r.json()  # type: ignore[no-any-return]

    async def press(self, run: str, kind: str, **kw: Any) -> str | None:
        (out,) = await self.send(self.event(run, kind, **kw))
        assert out["accepted"] == (out["code"] is None)
        return out["code"]  # type: ignore[no-any-return]

    async def photo(self, run: str, data: bytes | None = None) -> Any:
        return await self.c.put(
            f"{API}/me/runs/{run}/photo", headers=self.h, files={"photo": ("a.jpg", data or jpeg())}
        )

    async def drive(self, t: dict[str, Any], upto: str = "finish", start: str = "head") -> None:
        kinds = ("head", "arrive", "depart", "finish")
        for kind in kinds[kinds.index(start) :]:
            came = [s["item_id"] for s in t["stops"]] if kind == "depart" else []
            assert await self.press(t["run_id"], kind, came=came) is None
            if kind == "arrive":
                assert (await self.photo(t["run_id"])).status_code == 204
            if kind == upto:
                return


@pytest.fixture
def storage(app: FastAPI, tmp_path: Any) -> LocalStorage:
    s = LocalStorage(tmp_path)
    app.dependency_overrides[get_storage] = lambda: s
    return s


@pytest.fixture
async def world(  # type: ignore[no-untyped-def]
    client: AsyncClient,
    login_as: LoginAs,
    make_driver: DriverMaker,
    night,
    clock: FakeClock,
    storage: LocalStorage,
):
    """Ержан и Самат; Алма: рейсы в 22:00, 00:00, 02:00 и 04:00 по двое."""
    _, h = await login_as(Role.COMPANY_ADMIN)
    drivers = [await make_driver("Ержан"), await make_driver("Самат")]
    times = [t for t in ("22:00", "00:00", "02:00", "04:00") for _ in range(2)]
    venue, items = await night(h, "Алма", times)
    phones = {
        d.full_name: Phone(client, clock, bearer(await login(client, d.phone))) for d in drivers
    }
    await build(client, h)
    clock.now = almaty(28, 21, 30)
    admin = Admin(client, h)
    await admin.open()
    first = admin.owner("Алма#1") or ""
    other = admin.other("Алма#1")
    await admin.undo()
    await client.delete(admin.url, headers=h)
    return admin, phones[first], phones[other], venue, items


async def live(client: AsyncClient, a: Admin) -> dict[str, Any]:
    r = await client.get(f"{S}/live", headers=a.h)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def run_live(client: AsyncClient, a: Admin, run: str) -> dict[str, Any]:
    return next(r for r in (await live(client, a))["runs"] if r["run_id"] == run)


async def give_first_trip_away(a: Admin) -> None:
    await a.open()
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=a.who(a.other("Алма#1")))
    assert (await a.publish()).status_code == 200


async def test_whole_trip(world: Any, client: AsyncClient, clock: FakeClock) -> None:
    a, p, _, _, _ = world
    t = await p.trip()
    run = t["run_id"]
    people = [s["item_id"] for s in t["stops"]]
    assert t["step"] is None and t["meeting_at"].startswith("2030-11-28T17:00")
    assert t["arrive_at"].startswith("2030-11-28T16:55")
    assert t["wait_until"].startswith("2030-11-28T17:15")
    assert [s["phone"] for s in t["stops"]] == [None, None]

    assert await p.press(run, "head") is None
    t = await p.trip()
    assert t["step"] == "heading" and all(s["phone"].startswith("+7") for s in t["stops"])
    clock.now = almaty(28, 21, 55)
    assert (await p.photo(run)).status_code == 409  # ещё не на месте
    assert await p.press(run, "arrive") is None
    assert await p.press(run, "depart", came=people) == "photo_required"
    assert (await p.photo(run)).status_code == 204
    clock.now = almaty(28, 22, 14)
    assert await p.press(run, "depart", came=people[:1]) == "too_early"
    assert await p.press(run, "nobody") == "too_early"
    clock.now = almaty(28, 22, 15)
    assert await p.press(run, "depart", came=people[:1]) is None
    t = await p.trip()
    assert [s["came"] for s in t["stops"]] == [True, False] and t["step"] == "driving"
    assert all(s["phone"] for s in t["stops"])
    clock.now = almaty(28, 22, 40)
    assert await p.press(run, "finish") is None
    t = await p.trip()
    assert t["step"] == "done" and [s["phone"] for s in t["stops"]] == [None, None]
    r = await run_live(client, a, run)
    assert r["departed_at"].startswith("2030-11-28T17:15") and r["has_photo"]
    assert r["finished_at"].startswith("2030-11-28T17:40") and not r["by_admin"]


async def test_offline_batch_arrives_once_with_the_pressed_time(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    a, p, _, _, _ = world
    t = await p.trip()
    run = t["run_id"]
    e1 = p.event(run, "head", almaty(28, 21, 40))
    e2 = p.event(run, "arrive", almaty(28, 21, 54))
    clock.now = almaty(28, 22, 30)
    one = await p.send(e1, e2)
    two = await p.send(e1, e2)  # ответ потерялся — телефон отправил снова
    assert one == two and all(x["accepted"] for x in one)
    assert await db.scalar(select(func.count()).select_from(TripEvent)) == 2
    r = await run_live(client, a, run)
    assert r["heading_at"].startswith("2030-11-28T16:40")
    assert r["arrived_at"].startswith("2030-11-28T16:54")
    assert (await p.photo(run)).status_code == 204
    late = p.event(run, "depart", almaty(28, 22, 3), came=[t["stops"][0]["item_id"]])
    assert (await p.send(late))[0]["code"] == "too_early"  # в 22:03 таймер ещё шёл
    assert (await p.send(late))[0]["code"] == "too_early"  # и повтор отвечает так же


async def test_phone_clock_one_hour_ahead_cannot_cheat_the_timer(
    world: Any, clock: FakeClock
) -> None:
    _, p, *_ = world
    t = await p.trip()
    await p.drive(t, "arrive")
    clock.now = almaty(28, 22, 1)
    ahead = clock.now + timedelta(hours=1)
    e = p.event(t["run_id"], "depart", ahead, came=[t["stops"][0]["item_id"]])
    assert (await p.send(e, sent=ahead))[0]["code"] == "too_early"
    e = p.event(t["run_id"], "depart", ahead, came=[t["stops"][0]["item_id"]])
    assert (await p.send(e))[0]["code"] == "too_early"


async def test_nobody_came_gives_the_admin_advice(
    world: Any, client: AsyncClient, clock: FakeClock, db: AsyncSession
) -> None:
    a, p, *_ = world
    t = await p.trip()
    await p.drive(t, "arrive")
    clock.now = almaty(28, 22, 16)
    assert await p.press(t["run_id"], "nobody") is None
    assert (await p.trip())["step"] == "cancelled"
    advice = (await client.get(f"{S}/recommendations", headers=a.h)).json()
    assert any("больше не нужен" in e for r in advice for e in r["effects"])
    actions = list(await db.scalars(select(AuditEvent.action)))
    assert "plan.nobody_came" in actions
    done = await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=a.h)
    assert done.status_code == 200
    run = await db.get(TripRun, uuid.UUID(t["run_id"]))
    assert run is not None and run.step == "cancelled" and run.label == "Алма#1"  # для архива


async def test_other_drivers_trip_is_invisible(
    world: Any, client: AsyncClient, login_as: LoginAs
) -> None:
    a, p, q, *_ = world
    run = (await p.trip())["run_id"]
    assert await q.press(run, "head") == "trip_not_found"
    assert await q.press(str(uuid.uuid4()), "head") == "trip_not_found"
    await p.drive(await p.trip(), "arrive")
    assert (await q.photo(run)).status_code == 404
    url = f"{API}/runs/{run}/photo"
    assert (await client.get(url, headers=q.h)).status_code == 404
    _, venue_admin = await login_as(Role.VENUE_ADMIN)
    assert (await client.get(url, headers=venue_admin)).status_code == 404
    for h in (a.h, p.h):
        r = await client.get(url, headers=h)
        assert r.status_code == 200 and not Image.open(io.BytesIO(r.content)).getexif()
    e = p.event(run, "stop", reason="x")
    await p.send(e)
    assert (await q.send(e))[0]["accepted"] is False  # чужой id нажатия


async def test_rights(world: Any, client: AsyncClient, login_as: LoginAs) -> None:
    a, p, *_ = world
    trip_id = (await live(client, a))["runs"][0]["trip_id"]
    run = (await p.trip())["run_id"]
    ev = {"sent_at": "2030-11-28T17:00:00Z", "events": [p.event(run, "head")]}
    _, venue_admin = await login_as(Role.VENUE_ADMIN)
    for h in (p.h, venue_admin):
        calls = [
            client.get(f"{S}/live", headers=h),
            client.post(f"{API}/plan-trips/{trip_id}/step", headers=h, json={"action": "head"}),
            client.post(f"{API}/runs/{run}/resolve-stop", headers=h),
            client.put(f"{API}/company/contact", headers=h, json={"phone": "87010000001"}),
        ]
        assert [(await c).status_code for c in calls] == [403] * 4
    for h in (a.h, venue_admin):
        r = await client.post(f"{API}/me/trip-events", headers=h, json=ev)
        assert r.status_code == 403
        assert (await client.get(f"{API}/me/shift/{DATE}", headers=h)).status_code == 403


async def test_one_trip_at_a_time_and_forgotten_finish(world: Any, client: AsyncClient) -> None:
    _, p, *_ = world
    trips = (await p.shift())["trips"]
    assert len(trips) >= 2
    await p.drive(trips[0], "arrive")
    assert await p.press(trips[1]["run_id"], "head") == "one_active"
    people = [s["item_id"] for s in trips[0]["stops"]]
    assert await p.press(trips[0]["run_id"], "depart", came=people) is None
    assert await p.press(trips[1]["run_id"], "head") is None  # «Рейс завершён» забыл
    assert [t["step"] for t in (await p.shift())["trips"][:2]] == ["done", "heading"]


async def test_bad_photo(world: Any) -> None:
    _, p, *_ = world
    t = await p.trip()
    await p.drive(t, "arrive")
    r = await p.photo(t["run_id"], b"not a photo")
    assert code(r) == (422, "invalid_photo")


# --- План меняется на ходу ----------------------------------------------------------------------


async def test_new_plan_version_keeps_the_progress(world: Any, client: AsyncClient) -> None:
    a, p, *_ = world
    t = await p.trip()
    await p.drive(t, "depart")
    await a.open()
    assert a.trip("Алма#1")["state"] == "started"  # по нажатию, хотя по плану ещё рано
    await a.do("assign", trip_id=a.trip("Алма#4")["id"], driver_id=None)
    assert (await a.publish()).json()["version"] == 2
    again = await p.trip()
    assert again["run_id"] == t["run_id"] and again["step"] == "driving" and again["has_photo"]
    assert all(s["came"] for s in again["stops"])
    assert await p.press(t["run_id"], "finish") is None


async def test_rebuild_is_impossible_after_the_first_press(world: Any, client: AsyncClient) -> None:
    a, p, *_ = world
    await p.press((await p.trip())["run_id"], "head")
    assert code(await client.post(f"{S}/plans/final", headers=a.h)) == (409, "shift_running")


async def test_finished_early_is_frozen_for_editing(world: Any) -> None:
    a, p, *_ = world
    await p.drive(await p.trip())
    await a.open()
    assert a.trip("Алма#1")["state"] == "finished"
    r = await a.raw("assign", trip_id=a.trip("Алма#1")["id"], driver_id=None)
    assert code(r) == (409, "trip_finished")


async def test_late_driver_still_driving_can_be_edited(world: Any, clock: FakeClock) -> None:
    a, p, *_ = world
    await p.drive(await p.trip(), "depart")
    clock.now = almaty(28, 23, 30)  # по плану давно закончился, по нажатиям — нет
    await a.open()
    assert a.trip("Алма#1")["state"] == "started"
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=a.who(a.other("Алма#1")))
    assert any("люди уже в машине" in w["text"] for w in a.d["warnings"])


async def test_trip_given_to_another_driver(world: Any, client: AsyncClient) -> None:
    a, p, q, *_ = world
    t = await p.trip()
    await p.drive(t, "arrive")
    await give_first_trip_away(a)
    assert await p.press(t["run_id"], "depart") == "trip_moved"
    assert (await p.photo(t["run_id"])).status_code == 404
    new = next(x for x in (await q.shift())["trips"] if x["run_id"] == t["run_id"])
    assert new["step"] is None and not new["has_photo"]  # новый водитель едет с начала
    assert await q.press(t["run_id"], "head") is None
    assert (await client.get(f"{API}/runs/{t['run_id']}/photo", headers=p.h)).status_code == 404


async def test_deleted_trip(world: Any) -> None:
    a, p, *_ = world
    run = (await p.trip())["run_id"]
    await a.open()
    await a.do("delete", trip_id=a.trip("Алма#1")["id"])
    await a.publish()
    (out,) = await p.send(p.event(run, "head"))
    assert out["code"] == "trip_moved" and "больше нет" in out["message"]


async def test_driver_sees_what_changed_and_confirms(world: Any, client: AsyncClient) -> None:
    a, p, q, *_ = world
    both = {"Ержан", "Самат"}
    assert set((await live(client, a))["not_seen"]) == both
    for phone in (p, q):
        s = await phone.shift()
        assert s["needs_ack"] and s["changes"] == []
        body = {"shift_date": DATE, "plan_id": s["plan_id"]}
        r = await client.post(f"{API}/me/plan-acks", headers=phone.h, json=body)
        assert r.status_code == 204
        assert (await phone.shift())["needs_ack"] is False
    old = body
    assert (await live(client, a))["not_seen"] == []
    await give_first_trip_away(a)
    assert (await p.shift())["changes"] == ["Рейс Алма#1 снят с вас"]
    assert (await q.shift())["changes"] == ["Новый рейс Алма#1: на точке в 21:55"]
    assert set((await live(client, a))["not_seen"]) == both
    r = await client.post(f"{API}/me/plan-acks", headers=q.h, json=old)
    assert code(r) == (409, "plan_replaced")
    now = {"shift_date": DATE, "plan_id": (await q.shift())["plan_id"]}
    await client.post(f"{API}/me/plan-acks", headers=q.h, json=now)
    assert len((await live(client, a))["not_seen"]) == 1

    await a.open()
    t = a.trip("Алма#1")
    await a.do("order", trip_id=t["id"], item_ids=[s["item_id"] for s in reversed(t["stops"])])
    await a.publish()
    (line,) = (await q.shift())["changes"]
    assert line.startswith("Рейс Алма#1: порядок высадки: ")
    await a.open()
    await a.do("move", item_id=t["stops"][0]["item_id"], other_id=a.trip("Алма#2")["id"])
    await a.publish()
    assert any("убран Алма" in c for c in (await q.shift())["changes"])


async def test_advice_does_not_move_a_trip_already_pressed(world: Any, client: AsyncClient) -> None:
    """Водитель выехал раньше плана — советы этот рейс не трогают."""
    a, p, _, _, items = world
    t = await p.trip()
    await p.press(t["run_id"], "head")
    await client.patch(f"{API}/shift-items/{items[7]}", headers=a.h, json={"exit_time": "04:10"})
    await client.post(f"{API}/shift-items/{items[0]}/cancel", headers=a.h)
    for rec in (await client.get(f"{S}/recommendations", headers=a.h)).json():
        assert not any("Алма#1 передать" in e for e in rec["effects"])
    advice = (await client.get(f"{S}/recommendations", headers=a.h)).json()
    await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=a.h)
    again = await p.trip()
    assert again["run_id"] == t["run_id"] and again["step"] == "heading"


async def test_advice_expires_when_the_driver_presses_meanwhile(
    world: Any, client: AsyncClient
) -> None:
    a, p, *_ = world
    t = await p.trip()
    item = t["stops"][0]["item_id"]
    await client.patch(f"{API}/shift-items/{item}", headers=a.h, json={"exit_time": "22:10"})
    advice = (await client.get(f"{S}/recommendations", headers=a.h)).json()
    await p.press(t["run_id"], "head")
    r = await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=a.h)
    assert code(r) == (409, "recommendation_expired")


# --- Админ компании ------------------------------------------------------------------------------


async def step(client: AsyncClient, a: Admin, run: str, action: str, **kw: Any) -> Any:
    trip = (await run_live(client, a, run))["trip_id"]
    url = f"{API}/plan-trips/{trip}/step"
    return await client.post(url, headers=a.h, json={"action": action, **kw})


async def test_admin_can_do_everything_without_timer_and_photo(
    world: Any, client: AsyncClient, db: AsyncSession
) -> None:
    a, p, *_ = world
    t = await p.trip()
    run = t["run_id"]
    people = [s["item_id"] for s in t["stops"]]
    for action, now in (
        ("head", "heading"),
        ("arrive", "waiting"),
        ("depart", "driving"),
        ("finish", "done"),
        ("back", "driving"),
        ("back", "waiting"),
        ("back", "heading"),
        ("back", None),
        ("finish", "done"),  # сразу, без промежуточных шагов
    ):
        came = {"came": people[:1]} if action == "depart" else {}
        assert (await step(client, a, run, action, **came)).status_code == 204
        r = await run_live(client, a, run)
        assert r["step"] == now and r["by_admin"] == (now is not None)
    mine = await p.trip()
    assert mine["step"] == "done" and mine["by_admin"]
    assert [s["came"] for s in mine["stops"]] == [True, False]
    n = await db.scalar(select(func.count()).where(AuditEvent.action == "trip.step_by_admin"))
    assert n == 9
    ghost = f"{API}/plan-trips/{uuid.uuid4()}/step"
    r = await client.post(ghost, headers=a.h, json={"action": "head"})
    assert r.status_code == 404


async def test_dead_phone_late_presses_complete_but_do_not_undo(
    world: Any, client: AsyncClient, clock: FakeClock
) -> None:
    a, p, *_ = world
    t = await p.trip()
    run = t["run_id"]
    people = [s["item_id"] for s in t["stops"]]
    assert await p.press(run, "head") is None
    clock.now = almaty(28, 23)
    await step(client, a, run, "finish")
    queued = [
        p.event(run, "arrive", almaty(28, 21, 55)),
        p.event(run, "depart", almaty(28, 22, 3), came=people[:1]),
        p.event(run, "finish", almaty(28, 22, 30)),
    ]
    assert all(x["accepted"] for x in await p.send(*queued))
    r = await run_live(client, a, run)
    assert r["step"] == "done" and r["by_admin"]
    assert r["arrived_at"].startswith("2030-11-28T16:55")
    assert [x["came"] for x in r["people"]] == [True, False]
    assert r["finished_at"].startswith("2030-11-28T18:00")  # время админа не трогаем


async def test_admin_cancels_and_returns_the_people(
    world: Any, client: AsyncClient, db: AsyncSession
) -> None:
    a, p, *_ = world
    run = (await p.trip())["run_id"]
    assert (await step(client, a, run, "nobody")).status_code == 204  # таймер не мешает
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    assert plan["outdated"] is True
    await step(client, a, run, "back")
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    assert plan["outdated"] is False
    assert (await run_live(client, a, run))["step"] == "waiting"
    assert (await p.photo(run)).status_code == 204


async def test_stop_and_contact(world: Any, client: AsyncClient) -> None:
    a, p, *_ = world
    run = (await p.trip())["run_id"]
    assert (await client.get(f"{API}/company/contact", headers=p.h)).json() == {
        "phone": "+77000000000",
        "placeholder": True,
    }
    await p.press(run, "head")
    assert await p.press(run, "stop", reason="Пробил колесо") is None
    (alert,) = [x for x in (await live(client, a))["alerts"] if x["kind"] == "stopped"]
    assert "не может продолжать рейс Алма#1: Пробил колесо" in alert["text"]
    assert (await p.trip())["stopped"] is True
    r = await client.post(f"{API}/runs/{run}/resolve-stop", headers=a.h)
    assert r.status_code == 204 and (await live(client, a))["alerts"] == []
    r = await client.post(f"{API}/runs/{uuid.uuid4()}/resolve-stop", headers=a.h)
    assert r.status_code == 404
    for phone in ("8 701 555 12 34", "+7 701 555 12 35"):
        r = await client.put(f"{API}/company/contact", headers=a.h, json={"phone": phone})
        assert r.json()["placeholder"] is False
    got = (await client.get(f"{API}/company/contact", headers=p.h)).json()
    assert got["phone"] == "+77015551235"
    r = await client.put(f"{API}/company/contact", headers=a.h, json={"phone": "123"})
    assert r.status_code in (400, 422)


async def test_late_alerts(world: Any, client: AsyncClient, clock: FakeClock, app: FastAPI) -> None:
    a, p, *_ = world
    t = await p.trip()
    run = t["run_id"]

    async def texts() -> str:
        return " | ".join(x["text"] for x in (await live(client, a))["alerts"])

    assert await texts() == ""
    clock.now = almaty(28, 21, 58)
    assert "пора выезжать на рейс Алма#1 (на точке в 21:55)" in await texts()
    await p.press(run, "head")
    assert "ещё не на месте, рейс Алма#1" in await texts()
    await p.press(run, "arrive")
    await p.photo(run)
    assert await texts() == ""
    clock.now = almaty(28, 22, 18)
    assert "ещё не выехал с точки, рейс Алма#1" in await texts()
    people = [s["item_id"] for s in t["stops"]]
    clock.now = almaty(28, 23, 59)
    next_label = (await p.trip(1))["label"]
    assert await p.press(run, "depart", came=people) is None
    if (await p.trip(1))["arrive_at"].startswith("2030-11-28T18:55"):
        got = await texts()
        assert f"мин к рейсу {next_label} (на точке в 23:55)" in got
    clock.now = almaty(29, 4, 0)
    assert "задерживается" in await texts()

    class Broken:
        async def matrix(self, *_: Any) -> Any:
            raise RoutingUnavailable

    app.dependency_overrides[get_routing] = lambda: Broken()
    assert "задерживается" in await texts()  # без сервера маршрутов — по времени плана


async def test_no_plan_yet(client: AsyncClient, login_as: LoginAs) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    assert (await client.get(f"{S}/live", headers=h)).json() == {
        "runs": [],
        "alerts": [],
        "not_seen": [],
    }
    _, dh = await login_as(Role.DRIVER)
    body = {"shift_date": DATE, "plan_id": str(uuid.uuid4())}
    assert (await client.post(f"{API}/me/plan-acks", headers=dh, json=body)).status_code == 409
