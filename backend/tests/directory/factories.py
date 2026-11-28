"""Фабрики справочников для тестов."""

import itertools
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import Employee, Venue, VenueAdmin
from app.identity.models import User

_n = itertools.count(1)

VenueFactory = Callable[..., Awaitable[Venue]]
EmployeeFactory = Callable[..., Awaitable[Employee]]


@pytest.fixture
def venue_factory(db: AsyncSession) -> VenueFactory:
    async def make(*, admins: list[User] | None = None, **fields: Any) -> Venue:
        n = next(_n)
        venue = Venue(
            name=fields.pop("name", f"Заведение {n}"),
            kind=fields.pop("kind", "restaurant"),
            address_text=fields.pop("address_text", f"пр. Достык {n}"),
            pickup_lat=fields.pop("pickup_lat", 43.2389),
            pickup_lon=fields.pop("pickup_lon", 76.9455),
            **fields,
        )
        db.add(venue)
        await db.flush()
        for admin in admins or []:
            db.add(VenueAdmin(venue_id=venue.id, user_id=admin.id))
        await db.flush()
        await db.refresh(venue)
        return venue

    return make


@pytest.fixture
def employee_factory(db: AsyncSession) -> EmployeeFactory:
    async def make(venue: Venue, **fields: Any) -> Employee:
        n = next(_n)
        employee = Employee(
            venue_id=venue.id,
            full_name=fields.pop("full_name", f"Сотрудник {n}"),
            phone=fields.pop("phone", f"+7707{n:07d}"),
            home_lat=fields.pop("home_lat", 43.2621),
            home_lon=fields.pop("home_lon", 76.9223),
            location_source=fields.pop("location_source", "coordinates"),
            **fields,
        )
        db.add(employee)
        await db.flush()
        await db.refresh(employee)
        return employee

    return make
