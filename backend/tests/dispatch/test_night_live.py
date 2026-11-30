"""Полная ночь через API: настоящие дороги и база (uv run pytest -m valhalla tests/dispatch)."""

import time

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.directory.models import DriverProfile, Employee, Vehicle, Venue
from app.identity.models import Role, User
from app.routing.deps import get_routing
from app.routing.valhalla import ValhallaProvider
from app.shifts import rules
from app.shifts.models import NightRequest, NightRequestItem
from tests.conftest import FakeClock, LoginAs
from tests.dispatch.conftest import API, DATE, almaty
from tests.dispatch.test_builder import city

S = f"{API}/shifts/{DATE}"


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

    trips = sum(d["trips_count"] for d in plan["drivers"])
    print(
        f"\nплан {build_s:.1f} с, рейсов {trips}, без водителя {len(plan['uncovered'])}; "
        f"рекомендация {advice_s:.1f} с {[a['effects'] for a in advice]}; "
        f"применение {apply_s:.1f} с"
    )
    assert r.status_code == 200 and build_s < 60 and advice_s < 5
