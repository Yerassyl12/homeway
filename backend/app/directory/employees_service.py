"""Сотрудники заведений. Доступ админа заведения — только через access.py."""

import uuid
from typing import Any

from fastapi import status
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.errors import DomainError
from app.core.search import name_pattern, phone_digits
from app.directory.access import get_employee_for, get_venue_for, visible_venues
from app.directory.models import Employee, Venue
from app.directory.schemas import EmployeeIn, EmployeeOut, EmployeeUpdateIn, Location
from app.geo.schemas import LocationSource, Point
from app.geo.service import ensure_in_service_area, rounded
from app.identity.models import User
from app.identity.phone import normalize_phone


def home_point(employee: Employee) -> Point:
    return Point(lat=employee.home_lat, lon=employee.home_lon)


def to_out(employee: Employee, venue_name: str) -> EmployeeOut:
    return EmployeeOut(
        id=employee.id,
        venue_id=employee.venue_id,
        venue_name=venue_name,
        full_name=employee.full_name,
        phone=employee.phone,
        position=employee.position,
        home=home_point(employee),
        home_note=employee.home_note,
        location_source=LocationSource(employee.location_source),
        source_link=employee.source_link,
        is_active=employee.is_active,
        created_at=employee.created_at,
        updated_at=employee.updated_at,
    )


async def venue_name(db: AsyncSession, venue_id: uuid.UUID) -> str:
    return await db.scalar(select(Venue.name).where(Venue.id == venue_id)) or ""


def _apply_home(employee: Employee, home: Location) -> None:
    ensure_in_service_area(home.point)
    employee.home_lat, employee.home_lon = home.point.lat, home.point.lon
    employee.location_source = home.source
    # Ссылку храним только если точка из неё; после ручной правки ссылка уже не про эту точку.
    employee.source_link = home.link if home.source == LocationSource.TWOGIS_LINK else None


async def list_employees(
    db: AsyncSession,
    *,
    user: User,
    venue_id: uuid.UUID | None,
    q: str | None,
    active: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[EmployeeOut], int]:
    conditions: list[ColumnElement[bool]] = [visible_venues(user, Employee.venue_id)]
    if venue_id is not None:
        conditions.append(Employee.venue_id == venue_id)
    if active is not None:
        conditions.append(Employee.is_active.is_(active))
    if q and q.strip():
        condition: ColumnElement[bool] = Employee.full_name.ilike(name_pattern(q), escape="\\")
        for digits in phone_digits(q):
            condition = or_(condition, Employee.phone.like(f"%{digits}%"))
        conditions.append(condition)

    total = await db.scalar(select(func.count()).select_from(Employee).where(*conditions)) or 0
    rows = await db.execute(
        select(Employee, Venue.name)
        .join(Venue, Venue.id == Employee.venue_id)
        .where(*conditions)
        .order_by(Employee.full_name, Employee.id)
        .limit(limit)
        .offset(offset)
    )
    return [to_out(employee, name) for employee, name in rows], total


async def add_employee(
    db: AsyncSession, *, actor: User, venue: Venue, data: EmployeeIn, ip: str
) -> Employee:
    """Сотрудник + запись в журнал, без commit. Доступ к заведению проверяет вызывающий."""
    employee = Employee(
        venue_id=venue.id,
        full_name=data.full_name,
        phone=normalize_phone(data.phone),
        position=data.position or None,
        home_note=data.home_note or None,
    )
    _apply_home(employee, data.home)
    db.add(employee)
    await db.flush()
    await record_event(
        db,
        actor=actor,
        action="employee.created",
        entity_type="employee",
        entity_id=str(employee.id),
        payload={
            "venue_id": str(venue.id),
            "full_name": employee.full_name,
            "phone": employee.phone,
            "home": rounded(data.home.point),
            "location_source": employee.location_source,
        },
        ip=ip,
    )
    return employee


async def create_employee(
    db: AsyncSession, *, actor: User, venue_id: uuid.UUID, data: EmployeeIn, ip: str
) -> EmployeeOut:
    venue = await get_venue_for(db, actor, venue_id)
    if not venue.is_active:
        raise DomainError(
            "venue_inactive",
            "Заведение отключено: добавить сотрудника нельзя",
            status_code=status.HTTP_409_CONFLICT,
        )
    employee = await add_employee(db, actor=actor, venue=venue, data=data, ip=ip)
    await db.commit()
    await db.refresh(employee)
    return to_out(employee, venue.name)


async def get_employee(db: AsyncSession, *, user: User, employee_id: uuid.UUID) -> EmployeeOut:
    employee = await get_employee_for(db, user, employee_id)
    return to_out(employee, await venue_name(db, employee.venue_id))


async def update_employee(
    db: AsyncSession, *, actor: User, employee_id: uuid.UUID, data: EmployeeUpdateIn, ip: str
) -> EmployeeOut:
    employee = await get_employee_for(db, actor, employee_id)
    changes: dict[str, Any] = {}

    if data.full_name is not None and data.full_name != employee.full_name:
        changes["full_name"] = [employee.full_name, data.full_name]
        employee.full_name = data.full_name
    if data.phone is not None:
        phone = normalize_phone(data.phone)
        if phone != employee.phone:
            changes["phone"] = [employee.phone, phone]
            employee.phone = phone
    for field in ("position", "home_note"):
        if field in data.model_fields_set:
            new = getattr(data, field) or None
            if new != getattr(employee, field):
                changes[field] = [getattr(employee, field), new]
                setattr(employee, field, new)
    if data.home is not None:
        old = home_point(employee)
        old_source = employee.location_source
        _apply_home(employee, data.home)
        if (old.lat, old.lon) != (data.home.point.lat, data.home.point.lon):
            changes["home"] = [rounded(old), rounded(data.home.point)]
        if old_source != employee.location_source:
            changes["location_source"] = [old_source, employee.location_source]

    if changes:
        await record_event(
            db,
            actor=actor,
            action="employee.updated",
            entity_type="employee",
            entity_id=str(employee.id),
            payload={"venue_id": str(employee.venue_id), "changes": changes},
            ip=ip,
        )
        await db.commit()
        await db.refresh(employee)
    return to_out(employee, await venue_name(db, employee.venue_id))


async def set_active(
    db: AsyncSession, *, actor: User, employee_id: uuid.UUID, active: bool, ip: str
) -> EmployeeOut:
    employee = await get_employee_for(db, actor, employee_id)
    if employee.is_active != active:
        employee.is_active = active
        await record_event(
            db,
            actor=actor,
            action="employee.activated" if active else "employee.deactivated",
            entity_type="employee",
            entity_id=str(employee.id),
            payload={"venue_id": str(employee.venue_id)},
            ip=ip,
        )
        await db.commit()
        await db.refresh(employee)
    return to_out(employee, await venue_name(db, employee.venue_id))
