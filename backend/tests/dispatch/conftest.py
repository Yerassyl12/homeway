from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.directory.models import DriverProfile, Vehicle
from app.identity.models import Role, User
from app.routing.deps import get_routing
from app.routing.fake import FakeProvider
from app.shifts.rules import ALMATY
from tests.conftest import FakeClock, UserFactory
from tests.directory.factories import EmployeeFactory, VenueFactory, employee_factory, venue_factory

__all__ = ["employee_factory", "venue_factory"]

DATE = "2030-11-28"
API = "/api/v1"


def almaty(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2030, 11, day, hh, mm, tzinfo=ALMATY).astimezone(UTC)


@pytest.fixture
def fake_roads(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    app.dependency_overrides[get_routing] = lambda: FakeProvider()
    monkeypatch.setattr(get_settings(), "dispatch_solver_seconds", 1)
    yield


DriverMaker = Callable[..., Awaitable[User]]


@pytest.fixture
def make_driver(db: AsyncSession, user_factory: UserFactory) -> DriverMaker:
    n = 0

    async def make(name: str, seats: int = 4) -> User:
        nonlocal n
        n += 1
        user = await user_factory(Role.DRIVER, full_name=name)
        db.add(DriverProfile(user_id=user.id, home_lat=43.24 + n / 1000, home_lon=76.9))
        await db.flush()
        db.add(
            Vehicle(driver_id=user.id, plate=f"T{n:04d}", make_model="X", color="y", seats=seats)
        )
        await db.flush()
        return user

    return make


@pytest.fixture
def night(
    client: Any,
    clock: FakeClock,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> Callable[..., Awaitable[Any]]:
    """Заявка заведения: name, время выхода каждого человека → (заведение, [id записей])."""

    async def make(headers: dict[str, str], name: str, times: list[str]) -> Any:
        clock.now = almaty(28, 17)
        i = len(name)
        venue = await venue_factory(name=name, pickup_lat=43.24, pickup_lon=76.9 + i / 1000)
        base = f"{API}/venues/{venue.id}/shifts/{DATE}"
        r = await client.put(
            f"{base}/answer",
            headers=headers,
            json={"needed": True, "expected_people": max(1, len(times))},
        )
        assert r.status_code == 200, r.text
        items: list[str] = []
        for k, t in enumerate(times):
            person = await employee_factory(
                venue, full_name=f"{name} {k}", home_lat=43.26 + k / 1000, home_lon=76.92
            )
            r = await client.post(
                f"{base}/items",
                headers=headers,
                json={"employee_id": str(person.id), "exit_time": t},
            )
            assert r.status_code == 201, r.text
            items += [x["id"] for x in r.json()["items"] if x["employee_id"] == str(person.id)]
        return venue, items

    return make
