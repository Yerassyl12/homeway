"""Админ заведения А никак не видит и не меняет данные заведения Б: на всё — 404.

Каждый эндпоинт, принимающий id заведения или сотрудника, должен быть в этом списке.
"""

import pytest
from httpx import AsyncClient

from app.identity.models import Role
from tests.conftest import LoginAs
from tests.directory.factories import EmployeeFactory, VenueFactory
from tests.directory.test_employees import NEW

FOREIGN_CALLS = [
    ("get", "/api/v1/venues/{venue}", None),
    ("get", "/api/v1/venues/{venue}/employees", None),
    ("post", "/api/v1/venues/{venue}/employees", NEW),
    ("get", "/api/v1/employees/{employee}", None),
    ("patch", "/api/v1/employees/{employee}", {"full_name": "Взлом"}),
    ("post", "/api/v1/employees/{employee}/deactivate", None),
    ("post", "/api/v1/employees/{employee}/activate", None),
]


@pytest.mark.parametrize(("method", "path", "body"), FOREIGN_CALLS)
async def test_admin_of_a_gets_404_for_anything_of_b(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
    method: str,
    path: str,
    body: dict[str, object] | None,
) -> None:
    admin_a, headers = await login_as(Role.VENUE_ADMIN)
    await venue_factory(admins=[admin_a])
    venue_b = await venue_factory()
    employee_b = await employee_factory(venue_b, full_name="Чужой")

    r = await client.request(
        method, path.format(venue=venue_b.id, employee=employee_b.id), headers=headers, json=body
    )

    assert r.status_code == 404, r.text
    assert "Чужой" not in r.text


@pytest.mark.parametrize(("method", "path", "body"), FOREIGN_CALLS)
async def test_driver_gets_403(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
    method: str,
    path: str,
    body: dict[str, object] | None,
) -> None:
    _, headers = await login_as(Role.DRIVER)
    venue = await venue_factory()
    employee = await employee_factory(venue)

    r = await client.request(
        method, path.format(venue=venue.id, employee=employee.id), headers=headers, json=body
    )

    assert r.status_code == 403


async def test_admin_list_never_contains_foreign_employees(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    admin_a, headers = await login_as(Role.VENUE_ADMIN)
    venue_a = await venue_factory(admins=[admin_a])
    venue_b = await venue_factory()
    await employee_factory(venue_a, full_name="Свой")
    await employee_factory(venue_b, full_name="Чужой")

    r = await client.get(
        f"/api/v1/venues/{venue_a.id}/employees", headers=headers, params={"q": "ой"}
    )

    assert [e["full_name"] for e in r.json()["items"]] == ["Свой"]
