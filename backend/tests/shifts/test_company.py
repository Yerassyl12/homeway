"""Админ компании: сводка, поздние ответы, водители «не работает», данные для dispatch."""

from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import DriverProfile, Vehicle
from app.identity.models import Role
from app.shifts.rules import ALMATY
from tests.conftest import FakeClock, LoginAs, UserFactory, bearer, login
from tests.directory.factories import EmployeeFactory, VenueFactory

DATE = "2030-11-28"


def almaty(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2030, 11, day, hh, mm, tzinfo=ALMATY).astimezone(UTC)


async def make_driver(
    db: AsyncSession, user_factory: UserFactory, *, ready: bool = True, n: int = 0
):  # type: ignore[no-untyped-def]
    driver = await user_factory(Role.DRIVER, full_name=f"Водитель {n}")
    db.add(
        DriverProfile(
            user_id=driver.id, home_lat=43.25 if ready else None, home_lon=76.9 if ready else None
        )
    )
    await db.flush()
    if ready:
        db.add(
            Vehicle(
                driver_id=driver.id,
                plate=f"{n:03d}AAA02",
                make_model="Camry",
                color="белый",
                seats=4,
            )
        )
        await db.flush()
    return driver


async def test_summary_late_answers_and_input(
    client: AsyncClient,
    clock: FakeClock,
    login_as: LoginAs,
    user_factory: UserFactory,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
    db: AsyncSession,
) -> None:
    _, company = await login_as(Role.COMPANY_ADMIN)
    on_time_admin = await user_factory(Role.VENUE_ADMIN)
    late_admin = await user_factory(Role.VENUE_ADMIN)
    a = await venue_factory(name="А-ресторан", admins=[on_time_admin])
    b = await venue_factory(name="Б-ресторан", admins=[late_admin])
    await venue_factory(name="В-молчит")
    person = await employee_factory(a, full_name="Асель")
    h_a = bearer(await login(client, on_time_admin.phone))
    h_b = bearer(await login(client, late_admin.phone))

    clock.now = almaty(28, 17)
    await client.put(
        f"/api/v1/venues/{a.id}/shifts/{DATE}/answer",
        headers=h_a,
        json={"needed": True, "expected_people": 5},
    )
    await client.post(
        f"/api/v1/venues/{a.id}/shifts/{DATE}/items",
        headers=h_a,
        json={
            "employee_id": str(person.id),
            "exit_time": "01:00",
            "override": {"point": {"lat": 43.2, "lon": 76.95}, "source": "map_pin"},
        },
    )
    clock.now = almaty(28, 18, 40)
    since = almaty(28, 18).isoformat()
    await client.put(
        f"/api/v1/venues/{b.id}/shifts/{DATE}/answer",
        headers=h_b,
        json={"needed": True, "expected_people": 6},
    )

    summary = (await client.get(f"/api/v1/shifts/{DATE}", headers=company)).json()
    by_name = {v["venue_name"]: v for v in summary["venues"]}
    assert by_name["А-ресторан"]["answer"] == "on_time" and by_name["А-ресторан"]["selected"] == 1
    assert by_name["Б-ресторан"]["answer"] == "late"
    assert by_name["В-молчит"]["answer"] == "none"

    late = (
        await client.get(f"/api/v1/shifts/{DATE}/late", headers=company, params={"since": since})
    ).json()
    assert [x["venue_name"] for x in late] == ["Б-ресторан"] and late[0]["expected_people"] == 6
    later = await client.get(
        f"/api/v1/shifts/{DATE}/late", headers=company, params={"since": almaty(28, 19).isoformat()}
    )
    assert later.json() == []

    ready = await make_driver(db, user_factory, n=1)
    off = await make_driver(db, user_factory, n=2)
    await make_driver(db, user_factory, ready=False, n=3)
    r = await client.put(
        f"/api/v1/shifts/{DATE}/absences/{off.id}", headers=company, json={"reason": "заболел"}
    )
    assert r.status_code == 204

    drivers = {
        d["full_name"]: d
        for d in (await client.get(f"/api/v1/shifts/{DATE}/drivers", headers=company)).json()
    }
    assert drivers["Водитель 2"]["absent"] is True and drivers["Водитель 2"]["reason"] == "заболел"
    assert drivers["Водитель 3"]["complete"] is False

    data = (await client.get(f"/api/v1/shifts/{DATE}/input", headers=company)).json()
    assert [d["driver_id"] for d in data["drivers"]] == [str(ready.id)]
    (venue,) = data["venues"]
    assert venue["venue_name"] == "А-ресторан"
    assert venue["people"][0]["point"] == {"lat": 43.2, "lon": 76.95}  # разовый адрес

    back = await client.delete(f"/api/v1/shifts/{DATE}/absences/{off.id}", headers=company)
    assert back.status_code == 204
    data = (await client.get(f"/api/v1/shifts/{DATE}/input", headers=company)).json()
    assert len(data["drivers"]) == 2
    nobody = await client.put(
        f"/api/v1/shifts/{DATE}/absences/00000000-0000-0000-0000-000000000000",
        headers=company,
        json={"reason": "x"},
    )
    assert nobody.status_code == 404


async def test_company_endpoints_are_company_only(client: AsyncClient, login_as: LoginAs) -> None:
    for role in (Role.VENUE_ADMIN, Role.DRIVER):
        _, h = await login_as(role)
        for path in ("", "/late", "/drivers", "/input"):
            assert (await client.get(f"/api/v1/shifts/{DATE}{path}", headers=h)).status_code == 403
