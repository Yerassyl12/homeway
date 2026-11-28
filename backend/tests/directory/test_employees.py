from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.identity.models import Role
from tests.conftest import LoginAs
from tests.directory.factories import EmployeeFactory, VenueFactory

NEW = {
    "full_name": " Асель Нурланова ",
    "phone": "8 (701) 555-12-34",
    "position": "зал",
    "home": {
        "point": {"lat": 43.262281, "lon": 76.922389},
        "source": "2gis_link",
        "link": "https://2gis.kz/almaty/geo/9430047375177179/76.922389,43.262281",
    },
    "home_note": "3-й подъезд",
}


async def events(db: AsyncSession, action: str) -> list[AuditEvent]:
    return list(await db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def all_numbers(value: Any) -> list[float]:
    if isinstance(value, dict):
        return [n for v in value.values() for n in all_numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in all_numbers(v)]
    return [value] if isinstance(value, float) else []


async def test_venue_admin_adds_edits_and_removes_own_employee(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory, db: AsyncSession
) -> None:
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin], name="Алма")
    base = f"/api/v1/venues/{venue.id}/employees"

    created = await client.post(base, headers=headers, json=NEW)
    assert created.status_code == 201, created.text
    emp = created.json()
    assert emp["full_name"] == "Асель Нурланова"
    assert emp["phone"] == "+77015551234"
    assert emp["venue_name"] == "Алма"
    assert emp["home"] == {"lat": 43.262281, "lon": 76.922389}
    assert emp["location_source"] == "2gis_link" and emp["source_link"].startswith("https://2gis")

    moved = await client.patch(
        f"/api/v1/employees/{emp['id']}",
        headers=headers,
        json={
            "home": {"point": {"lat": 43.2625, "lon": 76.9226}, "source": "map_pin"},
            "position": None,
        },
    )
    assert moved.status_code == 200
    assert moved.json()["location_source"] == "map_pin"
    assert moved.json()["source_link"] is None
    assert moved.json()["position"] is None

    listed = await client.get(base, headers=headers)
    assert [e["id"] for e in listed.json()["items"]] == [emp["id"]]

    off = await client.post(f"/api/v1/employees/{emp['id']}/deactivate", headers=headers)
    assert off.json()["is_active"] is False
    assert (await client.get(base, headers=headers)).json()["total"] == 0
    hidden = await client.get(base, headers=headers, params={"active": "false"})
    assert hidden.json()["total"] == 1
    on = await client.post(f"/api/v1/employees/{emp['id']}/activate", headers=headers)
    assert on.json()["is_active"] is True

    for action in (
        "employee.created",
        "employee.updated",
        "employee.deactivated",
        "employee.activated",
    ):
        assert len(await events(db, action)) == 1, action
    (updated,) = await events(db, "employee.updated")
    assert set(updated.payload["changes"]) == {"home", "location_source", "position"}


async def test_audit_never_holds_exact_home_coordinates(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory, db: AsyncSession
) -> None:
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin])
    created = await client.post(f"/api/v1/venues/{venue.id}/employees", headers=headers, json=NEW)
    await client.patch(
        f"/api/v1/employees/{created.json()['id']}",
        headers=headers,
        json={"home": {"point": {"lat": 43.251234, "lon": 76.912345}, "source": "coordinates"}},
    )

    rows = await db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "employee"))
    numbers = [n for e in rows for n in all_numbers(e.payload)]
    assert numbers
    assert all(round(n, 3) == n for n in numbers)


async def test_validation(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin])
    base = f"/api/v1/venues/{venue.id}/employees"

    no_phone = {k: v for k, v in NEW.items() if k != "phone"}
    assert (await client.post(base, headers=headers, json=no_phone)).status_code == 422
    bad_phone = await client.post(base, headers=headers, json={**NEW, "phone": "123"})
    assert bad_phone.json()["error"]["code"] == "invalid_phone"
    far = {**NEW, "home": {"point": {"lat": 51.1, "lon": 71.4}, "source": "coordinates"}}
    assert (await client.post(base, headers=headers, json=far)).json()["error"]["code"] == (
        "point_outside_service_area"
    )
    no_home = {k: v for k, v in NEW.items() if k != "home"}
    assert (await client.post(base, headers=headers, json=no_home)).status_code == 422

    emp = await employee_factory(venue)
    other = await venue_factory(admins=[admin])
    move = await client.patch(
        f"/api/v1/employees/{emp.id}", headers=headers, json={"venue_id": str(other.id)}
    )
    assert move.status_code == 422


async def test_inactive_venue_does_not_accept_new_employees(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory
) -> None:
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin], is_active=False)

    r = await client.post(f"/api/v1/venues/{venue.id}/employees", headers=headers, json=NEW)

    assert r.status_code == 409
    assert r.json()["error"]["code"] == "venue_inactive"


async def test_company_admin_sees_everyone_with_filters(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    a = await venue_factory(name="А")
    b = await venue_factory(name="Б")
    await employee_factory(a, full_name="Данияр", phone="+77019998877")
    await employee_factory(b, full_name="Жанна")

    by_venue = await client.get(
        "/api/v1/employees", headers=headers, params={"venue_id": str(b.id)}
    )
    assert [e["full_name"] for e in by_venue.json()["items"]] == ["Жанна"]
    by_phone = await client.get("/api/v1/employees", headers=headers, params={"q": "8 701 999"})
    assert [e["full_name"] for e in by_phone.json()["items"]] == ["Данияр"]
    by_name = await client.get("/api/v1/employees", headers=headers, params={"q": "жан"})
    assert by_name.json()["total"] == 1

    created = await client.post(f"/api/v1/venues/{a.id}/employees", headers=headers, json=NEW)
    assert created.status_code == 201


async def test_only_company_admin_lists_all_employees(
    client: AsyncClient, login_as: LoginAs
) -> None:
    _, venue_admin = await login_as(Role.VENUE_ADMIN)
    _, driver = await login_as(Role.DRIVER)

    assert (await client.get("/api/v1/employees", headers=venue_admin)).status_code == 403
    assert (await client.get("/api/v1/employees", headers=driver)).status_code == 403


async def test_get_and_rename(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin])
    emp = await employee_factory(venue, full_name="Старое Имя", phone="+77010000001")

    got = await client.get(f"/api/v1/employees/{emp.id}", headers=headers)
    assert got.json()["full_name"] == "Старое Имя"
    r = await client.patch(
        f"/api/v1/employees/{emp.id}",
        headers=headers,
        json={"full_name": "Новое Имя", "phone": "8 701 000 00 02", "home_note": "  "},
    )
    assert r.json()["full_name"] == "Новое Имя" and r.json()["phone"] == "+77010000002"
    assert r.json()["home_note"] is None
