"""Кто какие заведения видит. ВСЕ запросы к справочникам фильтруются через этот файл.

Админ компании — все заведения; админ заведения — только связанные с ним; остальные — ничего.
Чужой объект выглядит как несуществующий (404, а не 403), чтобы его id нельзя было угадать.
"""

import uuid

from fastapi import status
from sqlalchemy import ColumnElement, false, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import DomainError
from app.directory.models import Employee, Venue, VenueAdmin
from app.identity.models import Role, User


def venue_not_found() -> DomainError:
    return DomainError(
        "venue_not_found", "Заведение не найдено", status_code=status.HTTP_404_NOT_FOUND
    )


def employee_not_found() -> DomainError:
    return DomainError(
        "employee_not_found", "Сотрудник не найден", status_code=status.HTTP_404_NOT_FOUND
    )


def visible_venues(user: User, venue_id: InstrumentedAttribute[uuid.UUID]) -> ColumnElement[bool]:
    """Условие WHERE: колонка с id заведения ссылается на заведение, видимое пользователю."""
    if user.role == Role.COMPANY_ADMIN:
        return true()
    if user.role == Role.VENUE_ADMIN:
        own = select(VenueAdmin.venue_id).where(VenueAdmin.user_id == user.id)
        return venue_id.in_(own)
    return false()


async def get_venue_for(db: AsyncSession, user: User, venue_id: uuid.UUID) -> Venue:
    venue = await db.scalar(
        select(Venue)
        .where(Venue.id == venue_id, visible_venues(user, Venue.id))
        .execution_options(populate_existing=True)
    )
    if venue is None:
        raise venue_not_found()
    return venue


async def get_employee_for(db: AsyncSession, user: User, employee_id: uuid.UUID) -> Employee:
    employee = await db.scalar(
        select(Employee)
        .where(Employee.id == employee_id, visible_venues(user, Employee.venue_id))
        .execution_options(populate_existing=True)
    )
    if employee is None:
        raise employee_not_found()
    return employee
