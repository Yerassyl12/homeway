"""GPS водителя: приём точек и где машины сейчас.

Пишем только смену: от первого «Еду на точку» до конца последнего рейса (решение пользователя).
Точки вне смены сервер отбрасывает и не хранит — место водителя в личное время никого не касается.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.dispatch.models import PlanTrip
from app.geo.schemas import Point
from app.geo.service import in_service_area
from app.identity.models import User
from app.routing.fake import haversine_m
from app.shifts import rules
from app.trips import steps
from app.trips.models import GpsPoint, TripRun
from app.trips.schemas import GpsIn, GpsOut, PositionOut
from app.trips.service import published

TAIL = timedelta(minutes=2)  # после «Рейс завершён» — пока водитель отъезжает
LOST = timedelta(minutes=2)  # точек нет дольше — «GPS пропал»
BAD_ACCURACY_M = 200

log = logging.getLogger("homeway.gps")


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
    dropped = {"вне смены": 0, "вне Алматы": 0, "неточная": 0}
    for p in data.points:
        at = steps.real_time(p.at, data.sent_at, now)
        day = rules.current_shift(at)
        if day not in by_day:
            by_day[day] = await window(db, driver.id, day)
        w = by_day[day]
        inside = w.start is not None and w.start <= at and (w.end is None or at <= w.end)
        if not inside:
            dropped["вне смены"] += 1
            continue
        if not in_service_area(p.lat, p.lon):
            dropped["вне Алматы"] += 1
            continue
        if p.accuracy_m is not None and p.accuracy_m > BAD_ACCURACY_M:
            dropped["неточная"] += 1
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
        from app.trips import drops  # drops использует service, а service — этот модуль

        for shift in by_day:
            await drops.detect(db, driver.id, shift)
    await db.commit()
    if len(rows) < len(data.points):
        # Без координат и имени — только сколько и почему не сохранили (для разбора проблем).
        log.warning(
            "GPS водителя %s: пришло %d, сохранено %d, отброшено %s",
            driver.id, len(data.points), len(rows), {k: v for k, v in dropped.items() if v},
        )  # fmt: skip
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


MAX_SPEED_MS = 50  # 180 км/ч: быстрее — скачок GPS, не дорога


def length_m(points: list[tuple[datetime, float, float]]) -> int | None:
    """Длина трека в метрах. Скачки GPS (быстрее 180 км/ч) не считаются."""
    if len(points) < 2:
        return None
    total = 0.0
    for (t1, a1, o1), (t2, a2, o2) in pairwise(points):
        d = haversine_m(Point(lat=a1, lon=o1), Point(lat=a2, lon=o2))
        seconds = max((t2 - t1).total_seconds(), 1)
        if d / seconds <= MAX_SPEED_MS:
            total += d
    return round(total)


async def track_m(
    db: AsyncSession, driver_id: uuid.UUID, start: datetime, end: datetime
) -> int | None:
    rows = await db.execute(
        select(GpsPoint.at, GpsPoint.lat, GpsPoint.lon)
        .where(GpsPoint.driver_id == driver_id, GpsPoint.at.between(start, end))
        .order_by(GpsPoint.at)
    )
    return length_m([(at, lat, lon) for at, lat, lon in rows])


async def fill_tracks(db: AsyncSession, runs: list[TripRun]) -> None:
    """Км по треку законченных рейсов — один раз, пока точки ещё хранятся."""
    for r in runs:
        if r.track_m is None and r.step in steps.OVER and r.driver_id and r.heading_at:
            end = r.finished_at or r.heading_at
            r.track_m = await track_m(db, r.driver_id, r.heading_at, end)


async def forget_old_points(db: AsyncSession, keep_days: int = 90) -> int:
    """Треки хранятся 90 дней; километры рейсов перед этим сохраняются."""
    border = clock.utcnow().date() - timedelta(days=keep_days)
    old = list(await db.scalars(select(TripRun).where(TripRun.shift_date < border)))
    await fill_tracks(db, old)
    result = await db.execute(delete(GpsPoint).where(GpsPoint.shift_date < border))
    await db.commit()
    return int(getattr(result, "rowcount", 0) or 0)
