"""Высадка в рейсе: по GPS сама, а когда GPS не увидел — «не подтверждено GPS»."""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.dispatch import service as plans
from app.dispatch.models import PlanTrip, PlanTripStop
from app.identity.models import User
from app.trips import dropoff
from app.trips.models import GpsPoint, TripRun, TripRunPerson
from app.trips.service import current_trip, not_found

LATE_CLOSE = timedelta(minutes=30)  # после планового конца рейс закрывается сам


async def _people(db: AsyncSession, trip_id: uuid.UUID) -> list[PlanTripStop]:
    return list(
        await db.scalars(
            select(PlanTripStop).where(PlanTripStop.trip_id == trip_id).order_by(PlanTripStop.seq)
        )
    )


async def _marks(db: AsyncSession, run_id: uuid.UUID) -> dict[uuid.UUID, TripRunPerson]:
    return {
        p.item_id: p
        for p in await db.scalars(select(TripRunPerson).where(TripRunPerson.run_id == run_id))
    }


def _riding(stops: list[PlanTripStop], marks: dict[uuid.UUID, TripRunPerson]) -> list[PlanTripStop]:
    """Кого везём: все, кроме отмеченных «не вышел»."""
    return [s for s in stops if not (s.item_id in marks and marks[s.item_id].came is False)]


async def _set(
    db: AsyncSession,
    run_id: uuid.UUID,
    item_id: uuid.UUID,
    marks: dict[uuid.UUID, TripRunPerson],
    at: datetime | None,
    source: str,
) -> None:
    row = marks.get(item_id)
    if row is None:
        row = TripRunPerson(run_id=run_id, item_id=item_id, came=True)
        db.add(row)
        marks[item_id] = row
    row.came = True
    row.dropped_at, row.drop_source = at, source


async def detect(db: AsyncSession, driver_id: uuid.UUID, day: date) -> list[uuid.UUID]:
    """Пришли точки — проверить высадки в рейсе, который водитель везёт. Вернёт закрытые рейсы."""
    closed = []
    for run in await db.scalars(
        select(TripRun).where(
            TripRun.driver_id == driver_id,
            TripRun.shift_date == day,
            TripRun.step == "driving",
            TripRun.departed_at.is_not(None),
        )
    ):
        found = await current_trip(db, run.id)
        if found is None:
            continue
        stops = await _people(db, found[0].id)
        marks = await _marks(db, run.id)
        riding = _riding(stops, marks)
        done = {
            str(s.item_id) for s in riding if marks.get(s.item_id) and marks[s.item_id].drop_source
        }
        fixes = [
            dropoff.Fix(p.at, p.lat, p.lon, p.accuracy_m)
            for p in await db.scalars(
                select(GpsPoint)
                .where(GpsPoint.driver_id == driver_id, GpsPoint.at >= run.departed_at)
                .order_by(GpsPoint.at)
            )
        ]
        homes = [dropoff.Home(str(s.item_id), s.lat, s.lon) for s in riding]
        for key, at in dropoff.dropped(fixes, homes, done).items():
            await _set(db, run.id, uuid.UUID(key), marks, at, "gps")
        if riding and all(marks.get(s.item_id) and marks[s.item_id].drop_source for s in riding):
            run.step = "done"
            run.finished_at = max(
                (m.dropped_at for m in marks.values() if m.dropped_at), default=clock.utcnow()
            )
            closed.append(run.id)
    await db.flush()
    return closed


async def close(
    db: AsyncSession, run: TripRun, trip_id: uuid.UUID, at: datetime, source: str
) -> None:
    """Рейс закрыт без GPS-высадки: кнопкой водителя, админом или по времени.

    Нажал водитель или админ — значит, довёз (driver/admin).
    Закрылся сам — «не подтверждено GPS».
    """
    stops = await _people(db, trip_id)
    marks = await _marks(db, run.id)
    for s in _riding(stops, marks):
        row = marks.get(s.item_id)
        # Кто вышел — неизвестно (никто не отметил) — так и оставляем, «вышел» не придумываем.
        if row is not None and row.came and not row.drop_source:
            await _set(
                db, run.id, s.item_id, marks, None if source == "unconfirmed" else at, source
            )
    await db.flush()


async def close_forgotten(db: AsyncSession) -> int:
    """Раз в минуту: рейс давно должен был закончиться, а высадку GPS не увидел — закрыть."""
    now = clock.utcnow()
    n = 0
    for run in await db.scalars(select(TripRun).where(TripRun.step == "driving")):
        found = await current_trip(db, run.id)
        if found is None or found[0].end_at + LATE_CLOSE > now:
            continue
        await close(db, run, found[0].id, now, "unconfirmed")
        run.step, run.finished_at = "done", now
        n += 1
    await db.commit()
    return n


async def fix(
    db: AsyncSession, *, actor: User, trip_id: uuid.UUID, item_id: uuid.UUID, dropped: bool
) -> None:
    """Админ исправляет: высажен / не высажен."""
    trip = await db.get(PlanTrip, trip_id)
    found = await current_trip(db, trip.run_id) if trip else None
    if trip is None or found is None:
        raise not_found()
    stops = await _people(db, found[0].id)
    if item_id not in {s.item_id for s in stops}:
        raise not_found()
    marks = await _marks(db, trip.run_id)
    await _set(
        db,
        trip.run_id,
        item_id,
        marks,
        clock.utcnow() if dropped else None,
        "admin" if dropped else "unconfirmed",
    )
    payload: dict[str, object] = {"label": trip.label, "dropped": dropped}
    await plans.log(db, actor, "trip.drop_fixed", "trip_run", trip.run_id, payload, None)
    await db.commit()
