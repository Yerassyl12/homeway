import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.directory.access import get_employee_for, get_venue_for, visible_venues
from app.directory.models import Venue
from app.identity.models import Role
from tests.conftest import UserFactory
from tests.directory.factories import EmployeeFactory, VenueFactory


async def test_who_sees_which_venues(
    db: AsyncSession, user_factory: UserFactory, venue_factory: VenueFactory
) -> None:
    company = await user_factory(Role.COMPANY_ADMIN)
    admin_a = await user_factory(Role.VENUE_ADMIN)
    driver = await user_factory(Role.DRIVER)
    a = await venue_factory(admins=[admin_a])
    b = await venue_factory()

    async def ids(user: object) -> set[object]:
        rows = await db.scalars(select(Venue.id).where(visible_venues(user, Venue.id)))  # type: ignore[arg-type]
        return set(rows)

    assert {a.id, b.id} <= await ids(company)
    assert await ids(admin_a) == {a.id}
    assert await ids(driver) == set()


async def test_foreign_objects_look_missing(
    db: AsyncSession,
    user_factory: UserFactory,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    admin_a = await user_factory(Role.VENUE_ADMIN)
    a = await venue_factory(admins=[admin_a])
    b = await venue_factory()
    mine = await employee_factory(a)
    foreign = await employee_factory(b)

    assert (await get_venue_for(db, admin_a, a.id)).id == a.id
    assert (await get_employee_for(db, admin_a, mine.id)).id == mine.id
    with pytest.raises(DomainError) as venue_err:
        await get_venue_for(db, admin_a, b.id)
    with pytest.raises(DomainError) as employee_err:
        await get_employee_for(db, admin_a, foreign.id)

    assert venue_err.value.status_code == 404
    assert employee_err.value.code == "employee_not_found"
