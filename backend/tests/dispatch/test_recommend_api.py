from datetime import date
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.identity.models import Role
from tests.conftest import FakeClock, LoginAs, bearer, login
from tests.dispatch.conftest import API, DATE, DriverMaker, almaty

S = f"{API}/shifts/{DATE}"
pytestmark = pytest.mark.usefixtures("fake_roads")


@pytest.fixture
async def published(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night, clock: FakeClock
):
    """Ержан и Самат, шесть рейсов по одному человеку: у обоих по три."""
    _, h = await login_as(Role.COMPANY_ADMIN)
    people = [await make_driver("Ержан"), await make_driver("Самат")]
    _, items = await night(h, "Алма", ["22:00", "23:00", "00:00", "01:00", "02:00", "03:00"])
    tokens = [bearer(await login(client, p.phone)) for p in people]
    plan = (await client.post(f"{S}/plans/final", headers=h)).json()
    r = await client.post(f"{API}/plans/{plan['id']}/publish", headers=h, json={})
    assert r.status_code == 200 and plan["uncovered"] == []
    clock.now = almaty(28, 21, 10)
    return h, items, plan, tokens


def counts(plan: dict[str, Any]) -> list[int]:
    return sorted(d["trips_count"] for d in plan["drivers"])


async def recs(client: AsyncClient, h: dict[str, str]) -> list[dict[str, Any]]:
    r = await client.get(f"{S}/recommendations", headers=h)
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def test_no_changes_no_advice(client: AsyncClient, published) -> None:  # type: ignore[no-untyped-def]
    h, *_ = published
    assert await recs(client, h) == []


async def test_removed_people_advice_apply_and_driver_sees_it(  # type: ignore[no-untyped-def]
    client: AsyncClient, published
) -> None:
    h, _, plan, tokens = published
    assert counts(plan) == [3, 3]
    samat = next(d for d in plan["drivers"] if d["full_name"] == "Самат")
    for trip in samat["trips"][1:]:  # у Самата остался бы один рейс из трёх
        item = trip["stops"][0]["item_id"]
        await client.post(f"{API}/shift-items/{item}/cancel", headers=h)

    keeps, minimal = await recs(client, h)
    assert keeps["title"] == "Водители не теряют рейсы" and minimal["title"] == "Минимум изменений"
    assert any("больше не нужен" in e for e in minimal["effects"])
    assert any("Самат (1 → 2)" in e and "Ержан (3 → 2)" in e for e in keeps["effects"])
    assert [r["id"] for r in await recs(client, h)] == [
        keeps["id"],
        minimal["id"],
    ]  # не пересчитано

    applied = await client.post(f"{API}/recommendations/{keeps['id']}/apply", headers=h)
    body = applied.json()
    assert body["version"] == 2 and body["status"] == "published" and body["outdated"] is False
    assert counts(body) == [2, 2]
    assert await recs(client, h) == []
    mine = (await client.get(f"{API}/me/shift/{DATE}", headers=tokens[1])).json()
    assert mine["version"] == 2 and mine["trips_count"] == 2
    again = await client.post(f"{API}/recommendations/{minimal['id']}/apply", headers=h)
    assert again.json()["error"]["code"] == "recommendation_expired"


async def test_new_person_and_changed_address(client: AsyncClient, published) -> None:  # type: ignore[no-untyped-def]
    h, items, _, _ = published
    other = {"point": {"lat": 43.3, "lon": 76.99}, "source": "map_pin"}
    await client.patch(
        f"{API}/shift-items/{items[0]}", headers=h, json={"override": other, "exit_time": "22:00"}
    )
    advice = await recs(client, h)
    body = (await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=h)).json()
    trips = [t for d in body["drivers"] for t in d["trips"]]
    (trip,) = [t for t in trips if t["stops"][0]["item_id"] == items[0]]
    assert trip["distance_m"] > 9000  # маршрут пересчитан до нового адреса
    assert len(trips) == 6


async def test_advice_expires_when_requests_change_again(client: AsyncClient, published) -> None:  # type: ignore[no-untyped-def]
    h, items, _, _ = published
    await client.post(f"{API}/shift-items/{items[5]}/cancel", headers=h)
    first = await recs(client, h)
    await client.patch(f"{API}/shift-items/{items[4]}", headers=h, json={"exit_time": "03:30"})
    r = await client.post(f"{API}/recommendations/{first[0]['id']}/apply", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "recommendation_expired"
    assert {x["id"] for x in await recs(client, h)}.isdisjoint({x["id"] for x in first})


async def test_advice_expires_when_the_trip_has_started(  # type: ignore[no-untyped-def]
    client: AsyncClient, published, clock: FakeClock
) -> None:
    h, items, _, _ = published
    await client.patch(f"{API}/shift-items/{items[0]}", headers=h, json={"exit_time": "22:10"})
    advice = await recs(client, h)
    clock.now = almaty(28, 22, 6)  # пока админ думал, водитель уже на точке
    r = await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=h)
    assert r.json()["error"]["code"] == "recommendation_expired"


async def test_nobody_came(client: AsyncClient, published, clock: FakeClock) -> None:  # type: ignore[no-untyped-def]
    h, _, plan, _ = published
    trips = sorted((t for d in plan["drivers"] for t in d["trips"]), key=lambda t: t["arrive_at"])
    url = f"{API}/plan-trips/{trips[0]['id']}/nobody-came"

    early = await client.post(url, headers=h)
    assert early.json()["error"]["code"] == "too_early"
    clock.now = almaty(28, 22, 16)
    advice = (await client.post(url, headers=h)).json()
    assert any("больше не нужен" in e for e in advice[0]["effects"])
    applied = await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=h)
    assert sum(counts(applied.json())) == 5
    replaced = await client.post(url, headers=h)
    assert replaced.json()["error"]["code"] == "plan_replaced"
    ghost = f"{API}/plan-trips/00000000-0000-0000-0000-000000000000/nobody-came"
    assert (await client.post(ghost, headers=h)).status_code == 404


async def test_absent_driver_after_publish(client: AsyncClient, published) -> None:  # type: ignore[no-untyped-def]
    h, _, plan, _ = published
    samat = next(d for d in plan["drivers"] if d["full_name"] == "Самат")
    await client.put(f"{S}/absences/{samat['driver_id']}", headers=h, json={"reason": "авария"})
    (advice,) = await recs(client, h)
    assert any("передать водителю Ержан" in e or "без водителя" in e for e in advice["effects"])
    body = (await client.post(f"{API}/recommendations/{advice['id']}/apply", headers=h)).json()
    done = {d["full_name"]: d["trips_count"] for d in body["drivers"]}
    assert done.get("Самат", 0) == 0 and done["Ержан"] + len(body["uncovered"]) == 6


async def test_only_company_admin_and_no_plan(client: AsyncClient, login_as: LoginAs) -> None:
    x = "00000000-0000-0000-0000-000000000000"
    for role in (Role.VENUE_ADMIN, Role.DRIVER):
        _, h = await login_as(role)
        assert (await client.get(f"{S}/recommendations", headers=h)).status_code == 403
        for path in (f"recommendations/{x}/apply", f"plan-trips/{x}/nobody-came"):
            assert (await client.post(f"{API}/{path}", headers=h)).status_code == 403
    _, h = await login_as(Role.COMPANY_ADMIN)
    assert (await client.get(f"{S}/recommendations", headers=h)).status_code == 404


async def test_rebuild_is_not_blocked_by_advice_search(  # type: ignore[no-untyped-def]
    client: AsyncClient, published, engine
) -> None:
    """Пока ищутся рекомендации, админ может построить план заново (найдено в браузере)."""
    h, *_ = published
    async with engine.connect() as other:
        key = {"k": date(2030, 11, 28).toordinal()}
        await other.execute(text("SELECT pg_advisory_xact_lock(2, :k)"), key)
        assert (await client.post(f"{S}/plans/final", headers=h)).status_code == 201


async def test_two_builds_at_once_are_refused(  # type: ignore[no-untyped-def]
    client: AsyncClient, published, engine
) -> None:
    h, *_ = published
    async with engine.connect() as other:
        key = {"k": date(2030, 11, 29).toordinal()}
        await other.execute(text("SELECT pg_advisory_xact_lock(:k)"), key)
        r = await client.post(f"{API}/shifts/2030-11-29/plans/final", headers=h)
        assert r.status_code == 409 and r.json()["error"]["code"] == "plan_building"
