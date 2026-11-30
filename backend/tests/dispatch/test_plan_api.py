import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.identity.models import Role
from tests.conftest import LoginAs, bearer, login
from tests.dispatch.conftest import API, DATE, DriverMaker

S = f"{API}/shifts/{DATE}"
pytestmark = pytest.mark.usefixtures("fake_roads")


async def test_full_flow_preliminary_final_publish_driver(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night, db: AsyncSession
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    erzhan, samat = await make_driver("Ержан"), await make_driver("Самат")
    alma, _ = await night(h, "Алма", ["23:00"] * 4 + ["01:30"] * 4)
    await night(h, "Мега", ["23:10"] * 3)
    me = bearer(await login(client, samat.phone))

    assert (await client.get(f"{S}/plan", headers=h)).status_code == 404
    r = await client.put(
        f"{API}/drivers/{erzhan.id}/assignment",
        headers=h,
        json={"venue_ids": [str(alma.id)], "daily_trips": 2},
    )
    assert r.json()["assigned"] is True

    pre = (await client.post(f"{S}/plans/preliminary", headers=h)).json()
    counts = {d["full_name"]: d["trips_count"] for d in pre["drivers"]}
    assert counts == {"Ержан": 2, "Самат": 1}
    early = (await client.get(f"{API}/me/shift/{DATE}", headers=me)).json()
    assert early["trips_count"] == 1 and early["published"] is False and early["trips"] == []

    final = (await client.post(f"{S}/plans/final", headers=h)).json()
    assert final["status"] == "draft" and final["uncovered"] == [] and final["warnings"] == []
    drivers = {d["full_name"]: d for d in final["drivers"]}
    assert [t["venue_name"] for t in drivers["Ержан"]["trips"]] == ["Алма", "Алма"]
    assert drivers["Самат"]["promised"] == 1
    trip = drivers["Самат"]["trips"][0]
    assert trip["venue_name"] == "Мега" and len(trip["stops"]) == 3 and trip["label"] == "Мега#1"
    assert trip["arrive_at"].startswith("2030-11-28T18:05")  # 23:10 Алматы − 5 минут
    etas = [s["eta"] for s in trip["stops"]]
    assert etas == sorted(etas) and etas[-1] == trip["end_at"]

    hidden = (await client.get(f"{API}/me/shift/{DATE}", headers=me)).json()
    assert hidden["published"] is False and hidden["trips"] == []  # черновик водителю не виден

    done = await client.post(f"{API}/plans/{final['id']}/publish", headers=h, json={})
    assert done.json()["status"] == "published"
    mine = (await client.get(f"{API}/me/shift/{DATE}", headers=me)).json()
    assert mine["version"] == 1 and [t["venue_name"] for t in mine["trips"]] == ["Мега"]
    assert all(s["phone"] is None for s in mine["trips"][0]["stops"])
    assert "Алма" not in str(mine)  # чужих рейсов не видит

    late = await client.post(f"{S}/plans/preliminary", headers=h)
    assert late.json()["error"]["code"] == "already_published"
    actions = set(await db.scalars(select(AuditEvent.action)))
    assert {"driver.assigned", "plan.preliminary_built", "plan.final_built", "plan.published"} <= (
        actions
    )


async def test_outdated_and_replaced_plans_cannot_be_published(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    await make_driver("Ержан")
    _, items = await night(h, "Алма", ["23:00", "23:00"])
    first = (await client.post(f"{S}/plans/final", headers=h)).json()
    assert first["outdated"] is False

    await client.patch(f"{API}/shift-items/{items[0]}", headers=h, json={"exit_time": "02:00"})
    assert (await client.get(f"{S}/plan", headers=h)).json()["outdated"] is True
    r = await client.post(f"{API}/plans/{first['id']}/publish", headers=h, json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_outdated"

    second = (await client.post(f"{S}/plans/final", headers=h)).json()
    assert second["version"] == 2
    old = await client.post(f"{API}/plans/{first['id']}/publish", headers=h, json={"force": True})
    assert old.json()["error"]["code"] == "plan_replaced"
    await client.post(f"{API}/shift-items/{items[1]}/cancel", headers=h)
    forced = await client.post(
        f"{API}/plans/{second['id']}/publish", headers=h, json={"force": True}
    )
    assert forced.json()["status"] == "published"


async def test_shortage_target_absence_and_not_needed(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    d1, d2 = await make_driver("Ержан"), await make_driver("Болеющий")
    await make_driver("Гость", 6)
    await night(h, "Алма", ["23:00"] * 4 + ["02:00"] * 4)
    quiet, _ = await night(h, "Тихое", ["23:00"])
    await client.put(
        f"{API}/venues/{quiet.id}/shifts/{DATE}/answer", headers=h, json={"needed": False}
    )
    await client.put(f"{S}/absences/{d2.id}", headers=h, json={"reason": "болеет"})
    r = await client.put(f"{S}/targets/{d1.id}", headers=h, json={"trips": 2})
    assert r.status_code == 204

    listed = {d["full_name"]: d for d in (await client.get(f"{S}/drivers", headers=h)).json()}
    assert listed["Ержан"]["target"] == 2 and listed["Гость"]["target"] is None
    plan = (await client.post(f"{S}/plans/final", headers=h)).json()
    by = {d["full_name"]: d for d in plan["drivers"]}
    assert by["Ержан"]["trips_count"] == 2 and by["Ержан"]["target"] == 2
    assert "Болеющий" not in by and "Тихое" not in str(plan["drivers"])
    assert "Водителю Гость не хватило рейса" in plan["warnings"]

    await client.put(f"{S}/targets/{d1.id}", headers=h, json={"trips": 1})
    for d in (await client.get(f"{S}/drivers", headers=h)).json():
        if d["full_name"] == "Гость":
            await client.put(f"{S}/absences/{d['driver_id']}", headers=h, json={"reason": "x"})
    plan = (await client.post(f"{S}/plans/final", headers=h)).json()
    assert len(plan["uncovered"]) == 1
    assert "без водителя" in plan["warnings"][0] and "Алма#" in plan["warnings"][0]

    assert (await client.delete(f"{S}/targets/{d1.id}", headers=h)).status_code == 204
    assert (await client.delete(f"{S}/targets/{d1.id}", headers=h)).status_code == 204


async def test_assignment_lifecycle(  # type: ignore[no-untyped-def]
    client: AsyncClient, login_as: LoginAs, make_driver: DriverMaker, night
) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)
    d = await make_driver("Ержан")
    a, _ = await night(h, "Алма", [])
    b, _ = await night(h, "Мегаполис", [])
    url = f"{API}/drivers/{d.id}/assignment"
    ghost = "00000000-0000-0000-0000-000000000000"

    assert (await client.get(url, headers=h)).json()["assigned"] is False
    await client.put(url, headers=h, json={"venue_ids": [str(a.id)], "daily_trips": 3})
    r = await client.put(url, headers=h, json={"venue_ids": [str(b.id)]})
    assert r.json()["venue_ids"] == [str(b.id)] and r.json()["daily_trips"] is None
    r = await client.delete(url, headers=h)
    assert r.json()["assigned"] is False and r.json()["venue_ids"] == [str(b.id)]
    bad = await client.put(url, headers=h, json={"venue_ids": [ghost]})
    assert bad.json()["error"]["code"] == "venue_not_found"
    nobody = await client.get(f"{API}/drivers/{ghost}/assignment", headers=h)
    assert nobody.status_code == 404
    missing = await client.post(f"{API}/plans/{ghost}/publish", headers=h, json={})
    assert missing.status_code == 404


async def test_only_company_admin(client: AsyncClient, login_as: LoginAs) -> None:
    x = "00000000-0000-0000-0000-000000000000"
    calls = [
        ("get", f"{API}/drivers/{x}/assignment", None),
        ("put", f"{API}/drivers/{x}/assignment", {"venue_ids": []}),
        ("delete", f"{API}/drivers/{x}/assignment", None),
        ("put", f"{S}/targets/{x}", {"trips": 1}),
        ("delete", f"{S}/targets/{x}", None),
        ("post", f"{S}/plans/preliminary", None),
        ("post", f"{S}/plans/final", None),
        ("get", f"{S}/plan", None),
        ("post", f"{API}/plans/{x}/publish", {}),
    ]
    for role in (Role.VENUE_ADMIN, Role.DRIVER):
        _, h = await login_as(role)
        for method, url, body in calls:
            assert (await client.request(method, url, headers=h, json=body)).status_code == 403
    _, admin = await login_as(Role.VENUE_ADMIN)
    assert (await client.get(f"{API}/me/shift/{DATE}", headers=admin)).status_code == 403
