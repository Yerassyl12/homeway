"""Смена для админа компании: сводка, поздние ответы, водители «не работает», данные dispatch."""

import uuid
from datetime import date, datetime

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.errors import DomainError
from app.directory.models import DriverPreferredVenue, DriverProfile, Employee, Vehicle, Venue
from app.dispatch.models import ShiftDriverTarget
from app.geo.schemas import Point
from app.identity.models import Role, User
from app.shifts import rules
from app.shifts.models import DriverShiftAbsence, NightRequest, NightRequestItem
from app.shifts.schemas import (
    DriverShiftOut,
    InputDriver,
    InputPerson,
    InputVenue,
    LateAnswerOut,
    ShiftInputOut,
    ShiftSummaryOut,
    VenueShiftSummary,
)


async def summary(db: AsyncSession, shift_date: date) -> ShiftSummaryOut:
    venues = list(
        await db.scalars(select(Venue).where(Venue.is_active.is_(True)).order_by(Venue.name))
    )
    requests = {
        r.venue_id: r
        for r in await db.scalars(select(NightRequest).where(NightRequest.shift_date == shift_date))
    }
    counts = dict(
        (
            await db.execute(
                select(NightRequest.venue_id, func.count())
                .join(NightRequestItem, NightRequestItem.request_id == NightRequest.id)
                .where(
                    NightRequest.shift_date == shift_date, NightRequestItem.cancelled_at.is_(None)
                )
                .group_by(NightRequest.venue_id)
            )
        ).all()
    )
    late_counts = dict(
        (
            await db.execute(
                select(NightRequest.venue_id, func.count())
                .join(NightRequestItem, NightRequestItem.request_id == NightRequest.id)
                .where(
                    NightRequest.shift_date == shift_date,
                    NightRequestItem.cancelled_at.is_(None),
                    NightRequestItem.added_late.is_(True),
                )
                .group_by(NightRequest.venue_id)
            )
        ).all()
    )
    rows = []
    for v in venues:
        r = requests.get(v.id)
        answered = r is not None and r.answered_at is not None
        rows.append(
            VenueShiftSummary(
                venue_id=v.id,
                venue_name=v.name,
                answer=("late" if r and r.answered_late else "on_time") if answered else "none",
                needed=r.needed if r else None,
                expected_people=r.expected_people if r else None,
                selected=counts.get(v.id, 0),
                late_changes=late_counts.get(v.id, 0),
                answered_at=r.answered_at if r else None,
            )
        )
    return ShiftSummaryOut(
        shift_date=shift_date,
        answer_deadline=rules.answer_deadline(shift_date),
        list_deadline=rules.list_deadline(shift_date),
        venues=rows,
    )


async def late_answers(
    db: AsyncSession, shift_date: date, since: datetime | None
) -> list[LateAnswerOut]:
    """Поздние ответы заведений (сами, после 18:00) — для уведомления в веб-панели."""
    stmt = (
        select(NightRequest, Venue.name, User.role)
        .join(Venue, Venue.id == NightRequest.venue_id)
        .join(User, User.id == NightRequest.answered_by)
        .where(
            NightRequest.shift_date == shift_date,
            NightRequest.answered_late.is_(True),
            User.role == Role.VENUE_ADMIN,
        )
        .order_by(NightRequest.answered_at)
    )
    if since is not None:
        stmt = stmt.where(NightRequest.answered_at > since)
    return [
        LateAnswerOut(
            venue_id=r.venue_id,
            venue_name=name,
            needed=r.needed,
            expected_people=r.expected_people,
            answered_at=r.answered_at,
        )
        for r, name, _ in await db.execute(stmt)
    ]


async def drivers(db: AsyncSession, shift_date: date) -> list[DriverShiftOut]:
    rows = await db.execute(
        select(
            User,
            DriverProfile.home_lat,
            Vehicle.id,
            DriverShiftAbsence.reason,
            ShiftDriverTarget.trips,
        )
        .outerjoin(DriverProfile, DriverProfile.user_id == User.id)
        .outerjoin(Vehicle, Vehicle.driver_id == User.id)
        .outerjoin(
            DriverShiftAbsence,
            (DriverShiftAbsence.driver_id == User.id)
            & (DriverShiftAbsence.shift_date == shift_date),
        )
        .outerjoin(
            ShiftDriverTarget,
            (ShiftDriverTarget.driver_id == User.id) & (ShiftDriverTarget.shift_date == shift_date),
        )
        .where(User.role == Role.DRIVER, User.is_active.is_(True))
        .order_by(User.full_name)
    )
    return [
        DriverShiftOut(
            driver_id=user.id,
            full_name=user.full_name,
            phone=user.phone,
            complete=home is not None and vehicle is not None,
            absent=reason is not None,
            reason=reason,
            target=target,
        )
        for user, home, vehicle, reason, target in rows
    ]


async def set_absent(
    db: AsyncSession, *, actor: User, shift_date: date, driver_id: uuid.UUID, reason: str, ip: str
) -> None:
    driver = await db.get(User, driver_id)
    if driver is None or driver.role != Role.DRIVER:
        raise DomainError(
            "driver_not_found", "Водитель не найден", status_code=status.HTTP_404_NOT_FOUND
        )
    absence = await db.get(DriverShiftAbsence, (driver_id, shift_date))
    if absence is None:
        db.add(
            DriverShiftAbsence(
                driver_id=driver_id, shift_date=shift_date, reason=reason, created_by=actor.id
            )
        )
    else:
        absence.reason = reason
    await record_event(
        db,
        actor=actor,
        action="shift.driver_absent",
        entity_type="driver",
        entity_id=str(driver_id),
        payload={"shift_date": shift_date.isoformat(), "reason": reason},
        ip=ip,
    )
    await db.commit()


async def clear_absent(
    db: AsyncSession, *, actor: User, shift_date: date, driver_id: uuid.UUID, ip: str
) -> None:
    absence = await db.get(DriverShiftAbsence, (driver_id, shift_date))
    if absence is not None:
        await db.delete(absence)
        await record_event(
            db,
            actor=actor,
            action="shift.driver_back",
            entity_type="driver",
            entity_id=str(driver_id),
            payload={"shift_date": shift_date.isoformat()},
            ip=ip,
        )
        await db.commit()


async def shift_input(db: AsyncSession, shift_date: date) -> ShiftInputOut:
    """Всё для плана смены: кого, откуда, куда и во сколько везти; какие водители есть."""
    rows = await db.execute(
        select(NightRequestItem, Employee, Venue)
        .join(NightRequest, NightRequest.id == NightRequestItem.request_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .join(Venue, Venue.id == NightRequest.venue_id)
        .where(
            NightRequest.shift_date == shift_date,
            NightRequestItem.cancelled_at.is_(None),
            NightRequest.needed.is_not(False),
            Venue.is_active.is_(True),
        )
        .order_by(Venue.name, NightRequestItem.exit_at)
    )
    venues: dict[uuid.UUID, InputVenue] = {}
    for item, employee, venue in rows:
        target = venues.setdefault(
            venue.id,
            InputVenue(
                venue_id=venue.id,
                venue_name=venue.name,
                pickup=Point(lat=venue.pickup_lat, lon=venue.pickup_lon),
                pickup_note=venue.pickup_note,
                people=[],
            ),
        )
        override = item.override_lat is not None and item.override_lon is not None
        target.people.append(
            InputPerson(
                item_id=item.id,
                employee_id=employee.id,
                full_name=employee.full_name,
                phone=employee.phone,
                exit_at=item.exit_at,
                point=Point(lat=item.override_lat, lon=item.override_lon)
                if override
                else Point(lat=employee.home_lat, lon=employee.home_lon),
            )
        )

    absent = select(DriverShiftAbsence.driver_id).where(DriverShiftAbsence.shift_date == shift_date)
    driver_rows = await db.execute(
        select(User, DriverProfile, Vehicle)
        .join(DriverProfile, DriverProfile.user_id == User.id)
        .join(Vehicle, Vehicle.driver_id == User.id)
        .where(
            User.role == Role.DRIVER,
            User.is_active.is_(True),
            DriverProfile.home_lat.is_not(None),
            User.id.not_in(absent),
        )
        .order_by(User.full_name)
    )
    driver_list = list(driver_rows)
    preferred: dict[uuid.UUID, list[uuid.UUID]] = {}
    if driver_list:
        for driver_id, venue_id in await db.execute(
            select(DriverPreferredVenue.driver_id, DriverPreferredVenue.venue_id).where(
                DriverPreferredVenue.driver_id.in_([u.id for u, _, _ in driver_list])
            )
        ):
            preferred.setdefault(driver_id, []).append(venue_id)
    return ShiftInputOut(
        shift_date=shift_date,
        venues=list(venues.values()),
        drivers=[
            InputDriver(
                driver_id=user.id,
                full_name=user.full_name,
                home=Point(lat=profile.home_lat, lon=profile.home_lon),
                seats=vehicle.seats,
                preferred_venue_ids=preferred.get(user.id, []),
            )
            for user, profile, vehicle in driver_list
        ],
    )
