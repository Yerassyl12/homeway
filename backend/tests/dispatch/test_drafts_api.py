"""Ручная правка через API: черновик, отмена, два админа, публикация, защита правок."""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.dispatch import scheduler
from app.identity.models import Role
from app.routing.fake import FakeProvider
from tests.conftest import FakeClock, LoginAs, bearer, login
from tests.dispatch.conftest import API, DATE, DriverMaker, almaty

S = f"{API}/shifts/{DATE}"
GHOST = "00000000-0000-0000-0000-000000000000"
pytestmark = pytest.mark.usefixtures("fake_roads")


class Admin:
    """Админ компании, который правит план."""

    def __init__(self, client: AsyncClient, h: dict[str, str]) -> None:
        self.c, self.h = client, h
        self.d: dict[str, Any] = {}

    async def open(self) -> dict[str, Any]:
        r = await self.c.post(f"{S}/draft", headers=self.h)
        assert r.status_code == 200, r.text
        self.d = r.json()
        return self.d

    @property
    def url(self) -> str:
        return f"{API}/drafts/{self.d['id']}"

    async def raw(self, kind: str, **kw: Any) -> Any:
        body = {"revision": self.d["revision"], "kind": kind, **kw}
        return await self.c.post(f"{self.url}/changes", headers=self.h, json=body)

    async def do(self, kind: str, **kw: Any) -> dict[str, Any]:
        r = await self.raw(kind, **kw)
        assert r.status_code == 200, r.text
        self.d = r.json()
        return self.d

    async def undo(self) -> Any:
        r = await self.c.post(
            f"{self.url}/undo", headers=self.h, json={"revision": self.d["revision"]}
        )
        if r.status_code == 200:
            self.d = r.json()
        return r

    async def publish(self, confirm: bool = True) -> Any:
        ok = [w["text"] for w in self.d["warnings"] if w["new"]] if confirm else []
        return await self.c.post(
            f"{self.url}/publish",
            headers=self.h,
            json={"revision": self.d["revision"], "confirmed": ok},
        )

    def trip(self, label: str) -> dict[str, Any]:
        return next(t for t in self.d["trips"] if t["label"] == label)

    def who(self, name: str) -> str:
        return next(d["driver_id"] for d in self.d["drivers"] if d["full_name"] == name)

    def owner(self, label: str) -> str | None:
        i = self.trip(label)["driver_id"]
        return next((d["full_name"] for d in self.d["drivers"] if d["driver_id"] == i), None)

    def other(self, label: str) -> str:
        return "Самат" if self.owner(label) == "Ержан" else "Ержан"


def code(r: Any) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


async def build(client: AsyncClient, h: dict[str, str], publish: bool = True) -> dict[str, Any]:
    plan = (await client.post(f"{S}/plans/final", headers=h)).json()
    if publish:
        r = await client.post(f"{API}/plans/{plan['id']}/publish", headers=h, json={})
        assert r.status_code == 200, r.text
    return plan  # type: ignore[no-any-return]


@pytest.fixture
async def world(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night, clock: FakeClock
):
    """Ержан и Самат; Алма: три рейса по двое (22:00, 00:00, 02:00); план опубликован."""
    _, h = await login_as(Role.COMPANY_ADMIN)
    drivers = [await make_driver("Ержан"), await make_driver("Самат")]
    venue, items = await night(h, "Алма", ["22:00", "22:00", "00:00", "00:00", "02:00", "02:00"])
    tokens = {d.full_name: bearer(await login(client, d.phone)) for d in drivers}
    await build(client, h)
    clock.now = almaty(28, 21, 10)
    a = Admin(client, h)
    await a.open()
    return a, venue, items, tokens


async def mine(client: AsyncClient, token: dict[str, str]) -> list[str]:
    r = await client.get(f"{API}/me/shift/{DATE}", headers=token)
    return [t["label"] for t in r.json()["trips"]]


async def test_driver_sees_the_change_only_after_publish(
    client: AsyncClient,
    world: Any,
    db: AsyncSession,
) -> None:
    a, _, _, tokens = world
    assert a.d["changes"] == [] and a.d["undo"] is None and a.d["base_published"]
    was, to = a.owner("Алма#1"), a.other("Алма#1")
    d = await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=a.who(to))
    assert d["changes"] == [f"Рейс Алма#1: {was} → {to}"] == [d["undo"]]
    assert a.trip("Алма#1")["edited"] and not a.trip("Алма#2")["edited"]
    assert "Алма#1" in await mine(client, tokens[was])
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    assert plan["edits"] == 1 and plan["version"] == 1

    r = await a.publish()
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2 and r.json()["status"] == "published"
    assert r.json()["edits"] == 0 and r.json()["outdated"] is False
    assert "Алма#1" not in await mine(client, tokens[was])
    assert "Алма#1" in await mine(client, tokens[to])
    (event,) = await db.scalars(
        select(AuditEvent).where(AuditEvent.action == "plan.edits_published")
    )
    assert event.payload["changes"] == [f"Рейс Алма#1: {was} → {to}"]
    assert "43.2" not in str(event.payload)  # домов в журнале нет
    assert (await client.get(f"{S}/draft", headers=a.h)).status_code == 404


async def test_every_action_and_undo_back_to_the_start(world: Any) -> None:
    a, venue, *_ = world
    start = a.d["trips"]
    t1, t2 = a.trip("Алма#1"), a.trip("Алма#2")
    flipped = [s["item_id"] for s in reversed(t1["stops"])]
    await a.do("order", trip_id=t1["id"], item_ids=flipped)
    assert [s["item_id"] for s in a.trip("Алма#1")["stops"]] == flipped
    await a.do("move", item_id=flipped[0], other_id=t2["id"])
    assert len(a.trip("Алма#2")["stops"]) == 3
    await a.do("move", item_id=flipped[1])
    assert [p["item_id"] for p in a.d["loose"]] == [flipped[1]]
    assert all(t["label"] != "Алма#1" for t in a.d["trips"])
    await a.do(
        "add",
        venue_id=str(venue.id),
        item_ids=flipped,
        driver_id=a.who("Самат"),
        arrive_at="2030-11-28T22:10:00+05:00",
    )
    new = next(t for t in a.d["trips"] if set(flipped) == {s["item_id"] for s in t["stops"]})
    assert new["arrive_at"].startswith("2030-11-28T17:10") and a.d["loose"] == []
    await a.do("delete", trip_id=new["id"])
    assert len(a.d["loose"]) == 2
    if a.owner("Алма#2") != a.owner("Алма#3"):
        await a.do("swap", trip_id=t2["id"], other_id=a.trip("Алма#3")["id"])
    await a.do("assign", trip_id=t2["id"], driver_id=None)
    assert any("Алма#2 остался без водителя" in w["text"] for w in a.d["warnings"] if w["new"])
    while a.d["undo"]:
        assert (await a.undo()).status_code == 200
    assert a.d["trips"] == start and a.d["changes"] == [] and a.d["loose"] == []
    assert code(await a.undo()) == (409, "nothing_to_undo")
    assert code(await a.publish()) == (409, "nothing_to_publish")


async def test_server_refuses_the_impossible(
    client: AsyncClient, world: Any, make_driver: DriverMaker
) -> None:
    a, venue, items, _ = world
    t = a.trip("Алма#1")["id"]
    mini = await make_driver("Крошка", 4)
    await client.put(f"{S}/absences/{mini.id}", headers=a.h, json={"reason": "болеет"})
    before = a.d["revision"]
    assert code(await a.raw("assign", trip_id=t, driver_id=str(mini.id))) == (
        409,
        "driver_unavailable",
    )
    assert code(await a.raw("assign", trip_id=t, driver_id=GHOST))[1] == "driver_unavailable"
    r = await a.raw("add", venue_id=str(venue.id), item_ids=items, driver_id=a.who("Самат"))
    assert code(r) == (409, "car_full") and "Самат" in r.json()["error"]["message"]
    r = await a.raw("add", venue_id=str(venue.id), item_ids=[items[0], items[0]])
    assert code(r)[1] == "wrong_people"
    far = {"arrive_at": "2031-01-01T00:00:00Z"}
    r = await a.raw("add", venue_id=str(venue.id), item_ids=[items[0]], **far)
    assert code(r) == (422, "invalid_time")
    assert code(await a.raw("add", venue_id=GHOST, item_ids=[items[0]]))[1] == "other_venue"
    assert (await a.raw("fly", trip_id=t)).status_code == 422
    assert (await client.get(f"{S}/draft", headers=a.h)).json()["revision"] == before


async def test_unavailable_driver_is_listed_with_a_reason(
    client: AsyncClient, world: Any, make_driver: DriverMaker, user_factory: Any
) -> None:
    a, *_ = world
    sick = await make_driver("Болеющий")
    await client.put(f"{S}/absences/{sick.id}", headers=a.h, json={"reason": "грипп"})
    await user_factory(Role.DRIVER, full_name="Без машины")
    url = f"{a.url}/trips/{a.trip('Алма#1')['id']}/drivers"
    out = (await client.get(url, headers=a.h)).json()
    by = {c["full_name"]: c for c in out}
    assert out[0]["full_name"] == a.other("Алма#1") and out[0]["reasons"] == []
    assert by["Болеющий"]["reasons"] == ["Не работает: грипп"]
    assert by["Без машины"]["possible"] is False
    missing = await client.get(f"{a.url}/trips/nope/drivers", headers=a.h)
    assert code(missing) == (409, "trip_not_found")


async def test_two_admins_do_not_overwrite_each_other(
    client: AsyncClient, world: Any, login_as: LoginAs
) -> None:
    a, *_ = world
    _, h2 = await login_as(Role.COMPANY_ADMIN, full_name="Второй")
    b = Admin(client, h2)
    assert (await b.open())["id"] == a.d["id"]
    await b.do("assign", trip_id=b.trip("Алма#2")["id"], driver_id=None)
    r = await a.raw("assign", trip_id=a.trip("Алма#2")["id"], driver_id=a.who("Самат"))
    assert code(r) == (409, "draft_changed")
    assert code(await a.publish()) == (409, "draft_changed")
    assert code(await a.undo()) == (409, "draft_changed")
    d = await a.open()
    assert d["updated_by"] == "Второй" and a.owner("Алма#2") is None


async def test_only_company_admin(client: AsyncClient, world: Any, login_as: LoginAs) -> None:
    a, *_ = world
    body = {"revision": 1, "kind": "delete", "trip_id": "x"}
    for role in (Role.VENUE_ADMIN, Role.DRIVER):
        _, h = await login_as(role)
        calls = [
            client.post(f"{S}/draft", headers=h),
            client.get(f"{S}/draft", headers=h),
            client.post(f"{a.url}/changes", headers=h, json=body),
            client.post(f"{a.url}/undo", headers=h, json={"revision": 1}),
            client.get(f"{a.url}/trips/x/drivers", headers=h),
            client.post(f"{a.url}/publish", headers=h, json={"revision": 1, "confirmed": []}),
            client.delete(a.url, headers=h),
        ]
        assert [(await c).status_code for c in calls] == [403] * 7


async def test_unknown_draft_and_no_plan(client: AsyncClient, login_as: LoginAs) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    u = f"{API}/drafts/{GHOST}"
    assert code(await client.post(f"{S}/draft", headers=h)) == (404, "plan_not_found")
    body = {"revision": 1, "kind": "delete", "trip_id": "x"}
    assert (await client.post(f"{u}/changes", headers=h, json=body)).status_code == 404
    assert (await client.get(f"{u}/trips/x/drivers", headers=h)).status_code == 404
    assert (await client.delete(u, headers=h)).status_code == 404


async def test_warnings_must_be_confirmed(world: Any, client: AsyncClient) -> None:
    a, *_ = world
    await a.do("delete", trip_id=a.trip("Алма#1")["id"])
    r = await a.publish(confirm=False)
    assert code(r) == (409, "warnings_not_confirmed")
    assert len([w for w in r.json()["error"]["details"]["warnings"] if "без рейса" in w]) == 2
    done = await a.publish()
    assert done.status_code == 200
    assert len([w for w in done.json()["warnings"] if "без рейса" in w]) == 2


async def test_started_trip_can_be_changed_finished_cannot(world: Any, clock: FakeClock) -> None:
    a, *_ = world
    clock.now = almaty(28, 21, 58)
    await a.open()
    t = a.trip("Алма#1")
    assert t["state"] == "started"
    await a.do("assign", trip_id=t["id"], driver_id=a.who(a.other("Алма#1")))
    assert any("уже начался" in w["text"] and w["new"] for w in a.d["warnings"])
    done = await a.publish()
    assert done.status_code == 200 and "уже начался" not in str(done.json()["warnings"])
    clock.now = almaty(28, 23, 0)
    await a.open()
    assert a.trip("Алма#1")["state"] == "finished"
    r = await a.raw("assign", trip_id=a.trip("Алма#1")["id"], driver_id=None)
    assert code(r) == (409, "trip_finished")


async def test_trip_that_finished_while_editing_stays_as_it_was(
    world: Any, clock: FakeClock
) -> None:
    a, venue, _, _ = world
    was = a.owner("Алма#1")
    people = [s["item_id"] for s in a.trip("Алма#1")["stops"]]
    await a.do("delete", trip_id=a.trip("Алма#1")["id"])
    await a.do("assign", trip_id=a.trip("Алма#3")["id"], driver_id=a.who(a.other("Алма#3")))
    clock.now = almaty(28, 23, 0)
    await a.open()
    assert a.owner("Алма#1") == was and a.d["loose"] == [] and len(a.d["changes"]) == 1
    r = await a.raw("add", venue_id=str(venue.id), item_ids=people, driver_id=a.who("Самат"))
    assert code(r) == (409, "trip_finished")
    assert (await a.publish()).status_code == 200


async def test_unpublished_trip_whose_time_has_passed(
    client: AsyncClient, world: Any, clock: FakeClock, employee_factory: Any
) -> None:
    a, venue, items, _ = world
    late = {"venue_id": str(venue.id), "driver_id": a.who("Самат")}
    await a.do("move", item_id=items[4])
    await a.do("add", **late, item_ids=[items[4]], arrive_at="2030-11-29T01:00:00+05:00")
    clock.now = almaty(29, 4)
    await a.open()  # опубликованный рейс состоялся — человек уехал в нём, дважды не везём
    assert a.d["changes"] == [] and code(await a.publish()) == (409, "nothing_to_publish")

    clock.now = almaty(28, 21, 20)
    fresh = await employee_factory(venue, full_name="Новенький")
    url = f"{API}/venues/{venue.id}/shifts/{DATE}/items"
    body = {"employee_id": str(fresh.id), "exit_time": "01:00"}
    await client.post(url, headers=a.h, json=body)
    await a.open()
    (person,) = a.d["loose"]
    await a.do("add", **late, item_ids=[person["item_id"]])
    clock.now = almaty(29, 4)
    await a.open()
    assert code(await a.publish()) == (409, "trip_finished")


async def test_autorun_at_21_leaves_edits_alone(
    client: AsyncClient,
    login_as: LoginAs,
    make_driver: DriverMaker,
    night: Any,
    clock: FakeClock,
    db: AsyncSession,
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    await make_driver("Ержан")
    await make_driver("Самат")
    await night(h, "Алма", ["23:00"])
    await build(client, h, publish=False)
    a = Admin(client, h)
    await a.open()

    async def tick() -> Any:
        async def roads(_: AsyncSession) -> FakeProvider:
            return FakeProvider()

        return await scheduler.tick(db, roads)

    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=None)
    clock.now = almaty(28, 21, 1)
    assert await tick() is None
    await a.open()
    assert a.owner("Алма#1") is None
    await a.undo()
    assert await tick() == "final"  # правок нет — компьютер строит план как обычно
    assert (await a.open())["base_version"] == 2


async def test_rebuild_asks_about_edits(client: AsyncClient, world: Any) -> None:
    a, *_ = world
    await a.do("assign", trip_id=a.trip("Алма#3")["id"], driver_id=None)
    assert code(await client.post(f"{S}/plans/final", headers=a.h)) == (409, "edits_exist")
    await a.open()
    assert a.owner("Алма#3") is None  # отказ ничего не стёр
    ok = await client.post(f"{S}/plans/final?discard_edits=true", headers=a.h)
    assert ok.status_code == 201 and ok.json()["edits"] == 0
    assert (await client.get(f"{S}/draft", headers=a.h)).status_code == 404


async def test_no_rebuild_once_the_first_trip_has_started(
    client: AsyncClient, world: Any, clock: FakeClock
) -> None:
    a, *_ = world
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    assert plan["can_rebuild"] is True
    newer = (await client.post(f"{S}/plans/final", headers=a.h)).json()  # построен, не опубликован
    clock.now = almaty(28, 21, 56)
    assert code(await client.post(f"{S}/plans/final", headers=a.h)) == (409, "shift_running")
    r = await client.post(f"{API}/plans/{newer['id']}/publish", headers=a.h, json={"force": True})
    assert code(r) == (409, "shift_running")
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    assert plan["can_rebuild"] is False and plan["status"] == "published" and plan["version"] == 1
    d = await a.open()
    assert d["base_version"] == 1
    await a.do("assign", trip_id=a.trip("Алма#3")["id"], driver_id=a.who(a.other("Алма#3")))
    assert (await a.publish()).json()["version"] == 3


async def test_draft_of_a_replaced_plan_is_not_published(client: AsyncClient, world: Any) -> None:
    a, _, items, _ = world
    await client.post(f"{API}/shift-items/{items[0]}/cancel", headers=a.h)
    (rec, *_) = (await client.get(f"{S}/recommendations", headers=a.h)).json()
    apply = f"{API}/recommendations/{rec['id']}/apply"
    await a.open()
    await a.do("assign", trip_id=a.trip("Алма#3")["id"], driver_id=None)
    assert code(await client.post(apply, headers=a.h)) == (409, "edits_exist")
    assert (await client.delete(a.url, headers=a.h)).status_code == 204
    assert (await client.post(apply, headers=a.h)).status_code == 200


async def test_requests_changed_while_editing(
    client: AsyncClient, world: Any, employee_factory: Any
) -> None:
    a, venue, _, _ = world
    to = a.other("Алма#2")
    await a.do("assign", trip_id=a.trip("Алма#2")["id"], driver_id=a.who(to))
    gone, moved = (s["item_id"] for s in a.trip("Алма#2")["stops"])
    await client.post(f"{API}/shift-items/{gone}/cancel", headers=a.h)
    await client.patch(f"{API}/shift-items/{moved}", headers=a.h, json={"exit_time": "00:30"})
    fresh = await employee_factory(venue, full_name="Новенький")
    await client.post(
        f"{API}/venues/{venue.id}/shifts/{DATE}/items",
        headers=a.h,
        json={"employee_id": str(fresh.id), "exit_time": "01:00"},
    )
    await a.open()
    t = a.trip("Алма#2")
    assert a.owner("Алма#2") == to and [s["item_id"] for s in t["stops"]] == [moved]
    assert t["arrive_at"].startswith("2030-11-28T19:25")
    assert [p["full_name"] for p in a.d["loose"]] == ["Новенький"]
    r = await a.publish()
    assert r.status_code == 200 and r.json()["outdated"] is False


async def test_advice_never_overrules_the_admin(
    client: AsyncClient, world: Any, login_as: LoginAs
) -> None:
    """Админ отдал Самату рейс вопреки закреплению — поздняя заявка этого не отменяет."""
    a, *_ = world
    plan = (await client.get(f"{S}/plan", headers=a.h)).json()
    for label in ("Алма#1", "Алма#2", "Алма#3"):  # все рейсы — Самату, даже сверх указанного
        if a.owner(label) != "Самат":
            await a.do("assign", trip_id=a.trip(label)["id"], driver_id=a.who("Самат"))
    flipped = [s["item_id"] for s in reversed(a.trip("Алма#3")["stops"])]
    await a.do("order", trip_id=a.trip("Алма#3")["id"], item_ids=flipped)
    await client.put(f"{S}/targets/{a.who('Самат')}", headers=a.h, json={"trips": 1})
    await a.open()
    assert any("указано рейсов 1, в плане 3" in w["text"] for w in a.d["warnings"])
    assert (await a.publish()).status_code == 200
    pinned = {t for t in ("Алма#1", "Алма#2", "Алма#3")}
    before = {t["label"]: t for d in plan["drivers"] for t in d["trips"]}
    ours = {
        label
        for label in pinned
        if before[label]["driver_id"] != a.who("Самат") or label == "Алма#3"
    }
    for item in flipped:
        await client.patch(f"{API}/shift-items/{item}", headers=a.h, json={"exit_time": "02:10"})
    for rec in (await client.get(f"{S}/recommendations", headers=a.h)).json():
        assert not any("передать" in e for e in rec["effects"] if any(o in e for o in ours)), rec
    best = (await client.get(f"{S}/recommendations", headers=a.h)).json()[-1]
    body = (await client.post(f"{API}/recommendations/{best['id']}/apply", headers=a.h)).json()
    trips = {t["label"]: t for d in body["drivers"] for t in d["trips"]}
    assert all(trips[label]["driver_id"] == a.who("Самат") for label in ours)
    assert [s["item_id"] for s in trips["Алма#3"]["stops"]] == flipped  # и порядок его
    assert trips["Алма#3"]["arrive_at"].startswith("2030-11-28T21:05")


async def test_nobody_came_works_after_edits(
    client: AsyncClient, world: Any, clock: FakeClock
) -> None:
    a, *_ = world
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=a.who(a.other("Алма#1")))
    plan = (await a.publish()).json()
    clock.now = almaty(28, 22, 5)
    trip = next(t for d in plan["drivers"] for t in d["trips"] if t["label"] == "Алма#1")
    r = await client.post(f"{API}/plan-trips/{trip['id']}/nobody-came", headers=a.h)
    assert r.status_code == 200 and any(
        "больше не нужен" in e for x in r.json() for e in x["effects"]
    )
    await a.open()
    assert a.trip("Алма#1")["state"] == "finished"  # отменённый рейс — уже история
    assert a.d["loose"] == []


async def test_discard_returns_the_published_plan(
    client: AsyncClient, world: Any, db: AsyncSession
) -> None:
    a, *_ = world
    was = a.owner("Алма#1")
    await a.do("assign", trip_id=a.trip("Алма#1")["id"], driver_id=None)
    assert (await client.delete(a.url, headers=a.h)).status_code == 204
    await a.open()
    assert a.owner("Алма#1") == was and a.d["changes"] == []
    actions = list(await db.scalars(select(AuditEvent.action)))
    assert actions.count("plan.edits_discarded") == 1
