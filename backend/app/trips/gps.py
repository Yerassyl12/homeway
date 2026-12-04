"""GPS водителя: приём точек и где машины сейчас.

Пишем только смену: от первого «Еду на точку» до конца последнего рейса (решение пользователя).
Точки вне смены сервер отбрасывает и не хранит — место водителя в личное время никого не касается.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.dispatch.models import PlanTrip
from app.geo.service import in_service_area
from app.identity.models import User
from app.shifts import rules
from app.trips import steps
from app.trips.models import GpsPoint, TripRun
from app.trips.schemas import GpsIn, GpsOut, PositionOut
from app.trips.service import published

TAIL = timedelta(minutes=2)  # после «Рейс завершён» — пока водитель отъезжает
LOST = timedelta(minutes=2)  # точек нет дольше — «GPS пропал»
BAD_ACCURACY_M = 200


@dataclass
class Window:
    start: datetime | None  # первое «Еду на точку»
    end: datetime | None  # None — смена ещё идёт


async def window(db: AsyncSession, driver_id: uuid.UUID, day: date) -> Window:
    runs = list(
        await db.scalars(
            select(TripRun).where(TripRun.driver_id == driver_id, TripRun.shift_date == day)
        )
    )
    started = [r.heading_at for r in runs if r.heading_at]
    if not started:
        return Window(None, None)
    if any(r.step in steps.ACTIVE for r in runs):
        return Window(min(started), None)
    # Начатые закончены, но в плане есть ещё рейсы — смена идёт: едет к следующему.
    plan = await published(db, day)
    done = {r.id for r in runs if r.step in steps.OVER}
    if plan is not None:
        rest = await db.scalar(
            select(func.count())
            .select_from(PlanTrip)
            .where(
                PlanTrip.plan_id == plan.id,
                PlanTrip.driver_id == driver_id,
                PlanTrip.run_id.not_in(done),
            )
        )
        if rest:
            return Window(min(started), None)
    ends = [r.finished_at for r in runs if r.finished_at]
    return Window(min(started), max(ends) + TAIL if ends else None)


async def receive(db: AsyncSession, *, driver: User, data: GpsIn) -> GpsOut:
    now = clock.utcnow()
    by_day: dict[date, Window] = {}
    rows = []
    for p in data.points:
        at = steps.real_time(p.at, data.sent_at, now)
        day = rules.current_shift(at)
        if day not in by_day:
            by_day[day] = await window(db, driver.id, day)
        w = by_day[day]
        inside = w.start is not None and w.start <= at and (w.end is None or at <= w.end)
        if not inside or not in_service_area(p.lat, p.lon):
            continue
        if p.accuracy_m is not None and p.accuracy_m > BAD_ACCURACY_M:
            continue
        rows.append(
            {
                "driver_id": driver.id,
                "shift_date": day,
                "at": at,
                "lat": p.lat,
                "lon": p.lon,
                "accuracy_m": p.accuracy_m,
                "speed_ms": p.speed_ms,
                "received_at": now,
            }
        )
    if rows:
        await db.execute(
            insert(GpsPoint).values(rows).on_conflict_do_nothing(index_elements=["driver_id", "at"])
        )
    await db.commit()
    return GpsOut(received=len(data.points), kept=len(rows))


async def positions(db: AsyncSession, day: date) -> list[PositionOut]:
    """Последняя точка каждого водителя смены."""
    newest = (
        select(GpsPoint.driver_id, func.max(GpsPoint.at).label("at"))
        .where(GpsPoint.shift_date == day)
        .group_by(GpsPoint.driver_id)
        .subquery()
    )
    rows = await db.execute(
        select(GpsPoint, User.full_name)
        .join(newest, (GpsPoint.driver_id == newest.c.driver_id) & (GpsPoint.at == newest.c.at))
        .join(User, User.id == GpsPoint.driver_id)
        .order_by(User.full_name)
    )
    now = clock.utcnow()
    out = []
    for p, name in rows:
        w = await window(db, p.driver_id, day)
        out.append(
            PositionOut(
                driver_id=p.driver_id,
                full_name=name,
                lat=p.lat,
                lon=p.lon,
                at=p.at,
                age_s=int((now - p.at).total_seconds()),
                on_shift=w.start is not None and w.end is None,
            )
        )
    return out


def lost(p: PositionOut) -> bool:
    return p.on_shift and p.age_s > LOST.total_seconds()


async def last_point(db: AsyncSession, driver_id: uuid.UUID, day: date) -> GpsPoint | None:
    return await db.scalar(
        select(GpsPoint)
        .where(GpsPoint.driver_id == driver_id, GpsPoint.shift_date == day)
        .order_by(GpsPoint.at.desc())
        .limit(1)
    )


async def on_shift_without_points(db: AsyncSession, day: date) -> list[uuid.UUID]:
    """Водители, у которых смена идёт, а точек нет совсем."""
    drivers = set(
        await db.scalars(
            select(TripRun.driver_id).where(
                TripRun.shift_date == day, TripRun.step.in_(steps.ACTIVE)
            )
        )
    ) - {None}
    seen = set(
        await db.scalars(select(GpsPoint.driver_id).where(GpsPoint.shift_date == day).distinct())
    )
    return sorted((d for d in drivers - seen if d), key=str)
