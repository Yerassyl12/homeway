"""Полная ночь через API: настоящие дороги и база (uv run pytest -m valhalla tests/dispatch)."""

import time
import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.directory.models import DriverProfile, Employee, Vehicle, Venue
from app.dispatch.models import Plan
from app.identity.models import Role, User
from app.routing.cache import clear
from app.routing.deps import get_routing
from app.routing.valhalla import ValhallaProvider
from app.shifts import rules
from app.shifts.models import NightRequest, NightRequestItem
from app.trips.models import PlanAck
from tests.conftest import FakeClock, LoginAs
from tests.dispatch.conftest import API, DATE, almaty
from tests.dispatch.test_builder import city

S = f"{API}/shifts/{DATE}"


def drivers_in_plan(plan: dict[str, Any]) -> list[uuid.UUID]:
    return [uuid.UUID(d["driver_id"]) for d in plan["drivers"] if d["trips"]]


@pytest.mark.valhalla
async def test_full_night_through_the_api(
    app: FastAPI, client: AsyncClient, db: AsyncSession, login_as: LoginAs, clock: FakeClock
) -> None:
    admin, h = await login_as(Role.COMPANY_ADMIN)
    points, people, drivers = city(40, 10, 170)
    day = almaty(28, 12).date()
    requests = {}
    for v in range(40):
        p = points[f"v{v}"]
        venue = Venue(
            name=f"Заведение {v}",
            kind="other",
            address_text="x",
            pickup_lat=p.lat,
            pickup_lon=p.lon,
        )
        db.add(venue)
        await db.flush()
        req = NightRequest(venue_id=venue.id, shift_date=day, needed=True, expected_people=10)
        db.add(req)
        await db.flush()
        requests[f"v{v}"] = (venue, req)
    for i, person in enumerate(people):
        venue, req = requests[person.venue]
        at = points[person.key]
        e = Employee(
            venue_id=venue.id,
            full_name=f"Человек {i}",
            phone=f"+7707{i:07d}",
            home_lat=at.lat,
            home_lon=at.lon,
            location_source="map_pin",
        )
        db.add(e)
        await db.flush()
        exit_at = rules.at(day, rules.parse_hhmm(f"{(18 + person.exit_s // 3600) % 24}:30"))
        db.add(
            NightRequestItem(
                request_id=req.id, employee_id=e.id, exit_at=exit_at, created_by=admin.id
            )
        )
    for i, d in enumerate(drivers):
        u = User(
            phone=f"+7708{i:07d}", full_name=f"Водитель {i}", role=Role.DRIVER, password_hash="x"
        )
        db.add(u)
        await db.flush()
        db.add(DriverProfile(user_id=u.id, home_lat=points[d.key].lat, home_lon=points[d.key].lon))
        await db.flush()
        db.add(Vehicle(driver_id=u.id, plate=f"L{i:05d}", make_model="X", color="y", seats=d.seats))
    await db.commit()
    clock.now = almaty(28, 21, 1)

    async with httpx.AsyncClient(timeout=120) as http:
        app.dependency_overrides[get_routing] = lambda: ValhallaProvider(
            http, base_url=get_settings().routing_url, duration_factor=1.1
        )
        started = time.perf_counter()
        plan = (await client.post(f"{S}/plans/final", headers=h)).json()
        build_s = time.perf_counter() - started
        r = await client.post(f"{API}/plans/{plan['id']}/publish", headers=h, json={})
        assert r.status_code == 200
        busy = max(plan["drivers"], key=lambda d: d["trips_count"])
        for stop in busy["trips"][-1]["stops"]:
            await client.post(f"{API}/shift-items/{stop['item_id']}/cancel", headers=h)
        started = time.perf_counter()
        advice = (await client.get(f"{S}/recommendations", headers=h)).json()
        advice_s = time.perf_counter() - started
        started = time.perf_counter()
        r = await client.post(f"{API}/recommendations/{advice[0]['id']}/apply", headers=h)
        apply_s = time.perf_counter() - started

        worst = {"открыть": 0.0, "действие": 0.0, "кому отдать": 0.0}

        async def timed(what: str, call: Any) -> Any:
            started = time.perf_counter()
            res = await call
            worst[what] = max(worst[what], time.perf_counter() - started)
            assert res.status_code == 200, res.text
            return res.json()

        clear()  # как после перезапуска сервера
        draft = await timed("открыть", client.post(f"{S}/draft", headers=h))
        base = f"{API}/drafts/{draft['id']}"
        for n in range(12):
            t = [t for t in draft["trips"] if t["state"] == "planned"][n * 9]
            drivers = await timed(
                "кому отдать", client.get(f"{base}/trips/{t['id']}/drivers", headers=h)
            )
            body: dict[str, Any] = {"revision": draft["revision"]}
            if n % 2:
                body |= {"kind": "move", "item_id": t["stops"][0]["item_id"]}
            else:
                body |= {"kind": "assign", "trip_id": t["id"]}
                body["driver_id"] = next(c["driver_id"] for c in drivers if c["possible"])
            draft = await timed("действие", client.post(f"{base}/changes", headers=h, json=body))
        draft = await timed(
            "действие",
            client.post(f"{base}/undo", headers=h, json={"revision": draft["revision"]}),
        )
        confirmed = [w["text"] for w in draft["warnings"] if w["new"]]
        started = time.perf_counter()
        done = await client.post(
            f"{base}/publish",
            headers=h,
            json={"revision": draft["revision"], "confirmed": confirmed},
        )
        assert done.status_code == 200, done.text
        publish_s = time.perf_counter() - started
        print(f"правка: {worst}, публикация {publish_s:.1f} с, изменений {draft['changes']}")

        # Живая смена: все водители видели прежний план, часть уже в пути.
        old = await db.scalar(select(Plan).where(Plan.version == 1, Plan.kind == "final"))
        assert old is not None
        for d in drivers_in_plan(done.json()):
            db.add(PlanAck(shift_date=day, driver_id=d, plan_id=old.id, acked_at=clock.now))
        await db.flush()
        live_s = []
        for _ in range(3):
            started = time.perf_counter()
            live = await client.get(f"{S}/live", headers=h)
            live_s.append(time.perf_counter() - started)
        assert live.status_code == 200, live.text
        print(f"живая смена {[round(x, 2) for x in live_s]} с, рейсов {len(live.json()['runs'])}")
        assert max(live_s[1:]) < 2

    trips = sum(d["trips_count"] for d in plan["drivers"])
    print(
        f"\nплан {build_s:.1f} с, рейсов {trips}, без водителя {len(plan['uncovered'])}; "
        f"рекомендация {advice_s:.1f} с {[a['effects'] for a in advice]}; "
        f"применение {apply_s:.1f} с"
    )
    assert worst["действие"] <= 2 and worst["кому отдать"] <= 2
    assert r.status_code == 200 and build_s < 60 and advice_s < 5
