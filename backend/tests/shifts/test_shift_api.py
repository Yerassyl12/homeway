"""Заявка заведения: ответ «нужна ли», люди, сроки 18:00 / 21:00, роли и изоляция."""

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.directory.models import Employee
from app.identity.models import Role
from app.shifts.rules import ALMATY
from tests.conftest import FakeClock, LoginAs
from tests.directory.factories import EmployeeFactory, VenueFactory

DATE = "2030-11-28"


def almaty(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2030, 11, day, hh, mm, tzinfo=ALMATY).astimezone(UTC)


@pytest.fixture
async def setup(login_as: LoginAs, venue_factory: VenueFactory, employee_factory: EmployeeFactory):  # type: ignore[no-untyped-def]
    admin, headers = await login_as(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin], name="Алма")
    people = [await employee_factory(venue, full_name=f"Сотрудник {i}") for i in range(3)]
    base = f"/api/v1/venues/{venue.id}/shifts/{DATE}"
    return headers, venue, people, base


async def test_answer_on_time_and_cars_hint(
    client: AsyncClient,
    clock: FakeClock,
    setup,
    db: AsyncSession,  # type: ignore[no-untyped-def]
) -> None:
    headers, _, _, base = setup
    clock.now = almaty(28, 15)

    empty = await client.get(base, headers=headers)
    assert empty.json()["needed"] is None and empty.json()["answer_state"] == "on_time"
    assert empty.json()["quick_times"][0] == "22:00"

    r = await client.put(
        f"{base}/answer", headers=headers, json={"needed": True, "expected_people": 9}
    )
    body = r.json()
    assert r.status_code == 200
    assert body["cars_hint"] == 3 and body["answered_late"] is False
    event = await db.scalar(select(AuditEvent).where(AuditEvent.action == "shift.answered"))
    assert event is not None and event.payload["expected_people"] == 9

    no = await client.put(
        f"{base}/answer", headers=headers, json={"needed": False, "expected_people": 5}
    )
    assert no.json()["expected_people"] is None and no.json()["needed"] is False
    missing = await client.put(f"{base}/answer", headers=headers, json={"needed": True})
    assert missing.json()["error"]["code"] == "expected_people_required"


async def test_late_answer_then_closed(
    client: AsyncClient, clock: FakeClock, setup, login_as: LoginAs
) -> None:  # type: ignore[no-untyped-def]
    headers, _, _, base = setup
    clock.now = almaty(28, 18, 30)
    late = await client.put(
        f"{base}/answer", headers=headers, json={"needed": True, "expected_people": 4}
    )
    assert late.json()["answered_late"] is True and late.json()["answer_state"] == "late"

    clock.now = almaty(28, 21, 5)
    closed = await client.put(f"{base}/answer", headers=headers, json={"needed": False})
    assert closed.status_code == 409 and closed.json()["error"]["code"] == "deadline_passed"
    view = await client.get(base, headers=headers)
    assert view.json()["can_answer"] is False and view.json()["can_add"] is False

    _, company = await login_as(Role.COMPANY_ADMIN)
    by_company = await client.put(f"{base}/answer", headers=company, json={"needed": False})
    assert by_company.status_code == 200


async def test_items_add_time_override_cancel(
    client: AsyncClient,
    clock: FakeClock,
    setup,  # type: ignore[no-untyped-def]
) -> None:
    headers, _, people, base = setup
    clock.now = almaty(28, 19)

    r = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[0].id), "exit_time": "00:30"},
    )
    assert r.status_code == 201
    (item,) = r.json()["items"]
    assert item["exit_time"] == "00:30" and item["exit_at"].startswith("2030-11-28T19:30")
    assert item["override"] is False and item["added_late"] is False

    dup = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[0].id), "exit_time": "01:00"},
    )
    assert dup.json()["error"]["code"] == "already_in_shift"
    bad_time = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[1].id), "exit_time": "15:00"},
    )
    assert bad_time.json()["error"]["code"] == "exit_time_outside_shift"

    other = {"point": {"lat": 43.25, "lon": 76.95}, "source": "map_pin"}
    upd = await client.patch(
        f"/api/v1/shift-items/{item['id']}",
        headers=headers,
        json={"exit_time": "01:30", "override": other, "override_note": "к сестре"},
    )
    moved = upd.json()["items"][0]
    assert moved["exit_time"] == "01:30" and moved["override"] is True
    assert moved["point"] == {"lat": 43.25, "lon": 76.95} and moved["override_note"] == "к сестре"

    back = await client.patch(
        f"/api/v1/shift-items/{item['id']}", headers=headers, json={"override": None}
    )
    assert back.json()["items"][0]["override"] is False
    assert back.json()["items"][0]["point"] == {
        "lat": people[0].home_lat,
        "lon": people[0].home_lon,
    }

    gone = await client.post(f"/api/v1/shift-items/{item['id']}/cancel", headers=headers)
    assert gone.json()["items"] == []
    again = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[0].id), "exit_time": "01:00"},
    )
    assert again.status_code == 201  # после снятия можно отметить снова


async def test_after_21_venue_admin_can_change_but_not_add(
    client: AsyncClient,
    clock: FakeClock,
    setup,
    login_as: LoginAs,
    db: AsyncSession,  # type: ignore[no-untyped-def]
) -> None:
    headers, _, people, base = setup
    clock.now = almaty(28, 20)
    added = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[0].id), "exit_time": "23:00"},
    )
    item_id = added.json()["items"][0]["id"]

    clock.now = almaty(28, 22)
    blocked = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(people[1].id), "exit_time": "23:00"},
    )
    assert (
        blocked.status_code == 409 and "администратор HomeWay" in blocked.json()["error"]["message"]
    )
    retime = await client.patch(
        f"/api/v1/shift-items/{item_id}", headers=headers, json={"exit_time": "02:00"}
    )
    assert retime.json()["items"][0]["exit_time"] == "02:00"

    _, company = await login_as(Role.COMPANY_ADMIN)
    late = await client.post(
        f"{base}/items",
        headers=company,
        json={"employee_id": str(people[1].id), "exit_time": "23:00"},
    )
    assert [i["added_late"] for i in late.json()["items"]] == [True, False]

    clock.now = almaty(29, 9)  # смена закончилась
    done = await client.post(f"/api/v1/shift-items/{item_id}/cancel", headers=headers)
    assert done.status_code == 409


async def test_inactive_and_foreign_employees(
    client: AsyncClient,
    clock: FakeClock,
    setup,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
    db: AsyncSession,  # type: ignore[no-untyped-def]
) -> None:
    headers, venue, people, base = setup
    clock.now = almaty(28, 12)
    stranger = await employee_factory(await venue_factory())
    gone = await employee_factory(venue, is_active=False)

    foreign = await client.post(
        f"{base}/items",
        headers=headers,
        json={"employee_id": str(stranger.id), "exit_time": "23:00"},
    )
    inactive = await client.post(
        f"{base}/items", headers=headers, json={"employee_id": str(gone.id), "exit_time": "23:00"}
    )

    assert foreign.status_code == 404 and inactive.json()["error"]["code"] == "employee_inactive"
    assert (
        await client.get(f"/api/v1/venues/{venue.id}/shifts/oops", headers=headers)
    ).status_code == 422
    today = await client.get(f"/api/v1/venues/{venue.id}/shifts/today", headers=headers)
    assert today.json()["shift_date"] == DATE
    # карточка сотрудника не тронута разовым адресом
    card = await db.get(Employee, people[0].id)
    assert card is not None and card.home_lat == people[0].home_lat


async def test_isolation_and_roles(
    client: AsyncClient,
    clock: FakeClock,
    setup,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,  # type: ignore[no-untyped-def]
) -> None:
    clock.now = almaty(28, 12)
    _, company = await login_as(Role.COMPANY_ADMIN)
    other_venue = await venue_factory()
    other_person = await employee_factory(other_venue)
    other_base = f"/api/v1/venues/{other_venue.id}/shifts/{DATE}"
    made = await client.post(
        f"{other_base}/items",
        headers=company,
        json={"employee_id": str(other_person.id), "exit_time": "23:00"},
    )
    foreign_item = made.json()["items"][0]["id"]
    headers, *_ = setup
    _, driver = await login_as(Role.DRIVER)

    for method, path, body in [
        ("get", other_base, None),
        ("put", f"{other_base}/answer", {"needed": False}),
        (
            "post",
            f"{other_base}/items",
            {"employee_id": str(other_person.id), "exit_time": "23:00"},
        ),
        ("patch", f"/api/v1/shift-items/{foreign_item}", {"exit_time": "01:00"}),
        ("post", f"/api/v1/shift-items/{foreign_item}/cancel", None),
    ]:
        assert (
            await client.request(method, path, headers=headers, json=body)
        ).status_code == 404, path
        assert (await client.request(method, path, headers=driver, json=body)).status_code == 403, (
            path
        )
