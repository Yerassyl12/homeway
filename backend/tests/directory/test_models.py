"""Ограничения базы и вычисляемые геоточки."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import DriverProfile, Employee, Vehicle, Venue
from app.identity.models import Role
from tests.conftest import UserFactory
from tests.directory.factories import EmployeeFactory, VenueFactory


async def test_geography_is_computed_from_lat_lon(
    db: AsyncSession, venue_factory: VenueFactory, employee_factory: EmployeeFactory
) -> None:
    venue = await venue_factory(pickup_lat=43.26, pickup_lon=76.92)
    employee = await employee_factory(venue, home_lat=43.26, home_lon=76.93)

    meters = await db.scalar(
        select(func.ST_Distance(Venue.pickup_point, Employee.home_point))
        .join(Employee, Employee.venue_id == Venue.id)
        .where(Employee.id == employee.id)
    )

    assert meters is not None
    assert 800 < meters < 830  # 0.01° долготы на широте Алматы ≈ 812 м


async def _expect_integrity_error(db: AsyncSession, obj: object) -> None:
    async with db.begin_nested():
        db.add(obj)
        with pytest.raises(IntegrityError):
            await db.flush()


async def test_constraints(db: AsyncSession, user_factory: UserFactory) -> None:
    driver = await user_factory(Role.DRIVER)
    other = await user_factory(Role.DRIVER)
    db.add_all([DriverProfile(user_id=driver.id), DriverProfile(user_id=other.id)])
    db.add(
        Vehicle(driver_id=driver.id, plate="123ABC02", make_model="Camry", color="белый", seats=4)
    )
    await db.flush()

    await _expect_integrity_error(
        db, Vehicle(plate="777AAA02", make_model="X", color="чёрный", seats=5)
    )
    await _expect_integrity_error(
        db, Vehicle(driver_id=other.id, plate="123ABC02", make_model="X", color="ч", seats=4)
    )
    await _expect_integrity_error(
        db, Vehicle(driver_id=driver.id, plate="555BBB02", make_model="X", color="ч", seats=6)
    )
    await _expect_integrity_error(
        db,
        Venue(name="X", kind="bar", address_text="a", pickup_lat=43.2, pickup_lon=76.9),
    )


async def test_driver_home_is_both_coordinates_or_none(
    db: AsyncSession, user_factory: UserFactory
) -> None:
    driver = await user_factory(Role.DRIVER)

    await _expect_integrity_error(db, DriverProfile(user_id=driver.id, home_lat=43.2))
