"""Заявки заведений на смену. Доступ — через access.py из directory, время — через rules.py."""

import math
import uuid
from datetime import UTC, date
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core import clock
from app.core.errors import DomainError
from app.directory.access import get_venue_for, visible_venues
from app.directory.models import Employee, Venue
from app.geo.schemas import LocationSource, Point
from app.geo.service import ensure_in_service_area, rounded
from app.identity.models import User
from app.shifts import rules
from app.shifts.models import NightRequest, NightRequestItem
from app.shifts.schemas import AnswerIn, ItemIn, ItemOut, ItemUpdateIn, ShiftOut

SEATS_PER_CAR = 4


def parse_shift_date(value: str) -> date:
    if value == "today":
        return rules.current_shift(clock.utcnow())
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise DomainError(
            "invalid_date",
            "Дата смены: today или ГГГГ-ММ-ДД",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc


def item_not_found() -> DomainError:
    return DomainError(
        "shift_item_not_found", "Запись не найдена", status_code=status.HTTP_404_NOT_FOUND
    )


def _allowed(check: Any, *args: Any) -> bool:
    try:
        check(*args)
    except DomainError:
        return False
    return True


async def _request(db: AsyncSession, venue_id: uuid.UUID, shift_date: date) -> NightRequest | None:
    return await db.scalar(
        select(NightRequest)
        .where(NightRequest.venue_id == venue_id, NightRequest.shift_date == shift_date)
        .execution_options(populate_existing=True)
    )


async def _request_or_create(
    db: AsyncSession, venue_id: uuid.UUID, shift_date: date
) -> NightRequest:
    request = await _request(db, venue_id, shift_date)
    if request is None:
        request = NightRequest(venue_id=venue_id, shift_date=shift_date)
        db.add(request)
        await db.flush()
    return request


def _item_out(item: NightRequestItem, employee: Employee) -> ItemOut:
    override = item.override_lat is not None and item.override_lon is not None
    point = (
        Point(lat=item.override_lat, lon=item.override_lon)
        if override
        else Point(lat=employee.home_lat, lon=employee.home_lon)
    )
    return ItemOut(
        id=item.id,
        employee_id=employee.id,
        full_name=employee.full_name,
        phone=employee.phone,
        position=employee.position,
        exit_time=item.exit_at.astimezone(rules.ALMATY).strftime("%H:%M"),
        exit_at=item.exit_at.astimezone(UTC),
        point=point,
        home_note=employee.home_note,
        override=override,
        override_note=item.override_note,
        added_late=item.added_late,
    )


async def _items(db: AsyncSession, request: NightRequest | None) -> list[ItemOut]:
    if request is None:
        return []
    rows = await db.execute(
        select(NightRequestItem, Employee)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(NightRequestItem.request_id == request.id, NightRequestItem.cancelled_at.is_(None))
        .order_by(NightRequestItem.exit_at, Employee.full_name)
    )
    return [_item_out(item, employee) for item, employee in rows]


async def view(db: AsyncSession, *, user: User, venue_id: uuid.UUID, shift_date: date) -> ShiftOut:
    venue = await get_venue_for(db, user, venue_id)
    request = await _request(db, venue.id, shift_date)
    now = clock.utcnow()
    people = request.expected_people if request and request.needed else None
    return ShiftOut(
        venue_id=venue.id,
        venue_name=venue.name,
        shift_date=shift_date,
        needed=request.needed if request else None,
        expected_people=people,
        cars_hint=math.ceil(people / SEATS_PER_CAR) if people else None,
        answered_at=request.answered_at if request else None,
        answered_late=request.answered_late if request else False,
        answer_state=rules.answer_state(shift_date, now),
        can_answer=_allowed(rules.ensure_can_answer, user, shift_date, now),
        can_add=_allowed(rules.ensure_can_add, user, shift_date, now),
        can_change=_allowed(rules.ensure_can_change, user, shift_date, now),
        answer_deadline=rules.answer_deadline(shift_date),
        list_deadline=rules.list_deadline(shift_date),
        quick_times=rules.quick_times(),
        items=await _items(db, request),
    )


async def answer(
    db: AsyncSession,
    *,
    user: User,
    venue_id: uuid.UUID,
    shift_date: date,
    data: AnswerIn,
    ip: str,
) -> ShiftOut:
    venue = await get_venue_for(db, user, venue_id)
    now = clock.utcnow()
    late = rules.ensure_can_answer(user, shift_date, now)
    if data.needed and data.expected_people is None:
        raise DomainError(
            "expected_people_required",
            "Укажите примерно, сколько человек нужно развезти",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    request = await _request_or_create(db, venue.id, shift_date)
    before = {"needed": request.needed, "expected_people": request.expected_people}
    request.needed = data.needed
    request.expected_people = data.expected_people if data.needed else None
    request.answered_at = now
    request.answered_by = user.id
    request.answered_late = late
    await record_event(
        db,
        actor=user,
        action="shift.answered",
        entity_type="venue",
        entity_id=str(venue.id),
        payload={
            "shift_date": shift_date.isoformat(),
            "needed": data.needed,
            "expected_people": request.expected_people,
            "late": late,
            "before": before,
        },
        ip=ip,
    )
    await db.commit()
    return await view(db, user=user, venue_id=venue.id, shift_date=shift_date)


def _apply_override(item: NightRequestItem, override: Any, note: str | None) -> None:
    if override is None:
        item.override_lat = item.override_lon = None
        item.override_source = item.override_link = item.override_note = None
        return
    ensure_in_service_area(override.point)
    item.override_lat, item.override_lon = override.point.lat, override.point.lon
    item.override_source = override.source
    item.override_link = override.link if override.source == LocationSource.TWOGIS_LINK else None
    item.override_note = note or None


async def add_item(
    db: AsyncSession,
    *,
    user: User,
    venue_id: uuid.UUID,
    shift_date: date,
    data: ItemIn,
    ip: str,
) -> ShiftOut:
    venue = await get_venue_for(db, user, venue_id)
    late = rules.ensure_can_add(user, shift_date, clock.utcnow())
    employee = await db.get(Employee, data.employee_id)
    if employee is None or employee.venue_id != venue.id:
        raise DomainError(
            "employee_not_found", "Сотрудник не найден", status_code=status.HTTP_404_NOT_FOUND
        )
    if not employee.is_active:
        raise DomainError(
            "employee_inactive",
            "Сотрудник убран из списка заведения",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    exit_at = rules.exit_at(shift_date, data.exit_time)
    request = await _request_or_create(db, venue.id, shift_date)
    duplicate = await db.scalar(
        select(NightRequestItem.id).where(
            NightRequestItem.request_id == request.id,
            NightRequestItem.employee_id == employee.id,
            NightRequestItem.cancelled_at.is_(None),
        )
    )
    if duplicate is not None:
        raise DomainError(
            "already_in_shift", "Этот человек уже отмечен", status_code=status.HTTP_409_CONFLICT
        )
    item = NightRequestItem(
        request_id=request.id,
        employee_id=employee.id,
        exit_at=exit_at,
        added_late=late,
        created_by=user.id,
    )
    _apply_override(item, data.override, data.override_note)
    db.add(item)
    await db.flush()
    await record_event(
        db,
        actor=user,
        action="shift.item_added",
        entity_type="shift_item",
        entity_id=str(item.id),
        payload={
            "venue_id": str(venue.id),
            "shift_date": shift_date.isoformat(),
            "employee_id": str(employee.id),
            "exit_time": data.exit_time,
            "override": rounded(data.override.point) if data.override else None,
            "late": late,
        },
        ip=ip,
    )
    await db.commit()
    return await view(db, user=user, venue_id=venue.id, shift_date=shift_date)


async def _item_for(
    db: AsyncSession, user: User, item_id: uuid.UUID
) -> tuple[NightRequestItem, NightRequest]:
    row = (
        await db.execute(
            select(NightRequestItem, NightRequest)
            .join(NightRequest, NightRequest.id == NightRequestItem.request_id)
            .where(
                NightRequestItem.id == item_id,
                NightRequestItem.cancelled_at.is_(None),
                visible_venues(user, NightRequest.venue_id),
            )
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise item_not_found()
    return row[0], row[1]


async def update_item(
    db: AsyncSession, *, user: User, item_id: uuid.UUID, data: ItemUpdateIn, ip: str
) -> ShiftOut:
    item, request = await _item_for(db, user, item_id)
    rules.ensure_can_change(user, request.shift_date, clock.utcnow())
    changes: dict[str, Any] = {}
    if data.exit_time is not None:
        new_exit = rules.exit_at(request.shift_date, data.exit_time)
        if new_exit != item.exit_at:
            old = item.exit_at.astimezone(rules.ALMATY).strftime("%H:%M")
            changes["exit_time"] = [old, data.exit_time]
            item.exit_at = new_exit
    if "override" in data.model_fields_set or "override_note" in data.model_fields_set:
        had = item.override_lat is not None
        _apply_override(item, data.override, data.override_note)
        changes["override"] = [had, data.override is not None]
    if changes:
        await record_event(
            db,
            actor=user,
            action="shift.item_updated",
            entity_type="shift_item",
            entity_id=str(item.id),
            payload={"shift_date": request.shift_date.isoformat(), "changes": changes},
            ip=ip,
        )
        await db.commit()
    return await view(db, user=user, venue_id=request.venue_id, shift_date=request.shift_date)


async def cancel_item(db: AsyncSession, *, user: User, item_id: uuid.UUID, ip: str) -> ShiftOut:
    item, request = await _item_for(db, user, item_id)
    now = clock.utcnow()
    rules.ensure_can_change(user, request.shift_date, now)
    item.cancelled_at = now
    item.cancelled_by = user.id
    await record_event(
        db,
        actor=user,
        action="shift.item_cancelled",
        entity_type="shift_item",
        entity_id=str(item.id),
        payload={
            "shift_date": request.shift_date.isoformat(),
            "employee_id": str(item.employee_id),
            "late": now >= rules.list_deadline(request.shift_date),
        },
        ip=ip,
    )
    await db.commit()
    return await view(db, user=user, venue_id=request.venue_id, shift_date=request.shift_date)


async def venue_name(db: AsyncSession, venue_id: uuid.UUID) -> str:
    return await db.scalar(select(Venue.name).where(Venue.id == venue_id)) or ""
