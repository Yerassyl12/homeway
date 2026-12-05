"""Архив: что было на самом деле. План — последний опубликованный, факт — шаги водителя.

Рейс, которого в последнем плане уже нет (никто не вышел, удалён после начала), берётся из
снимка в `trip_runs`. Рейс попадает в архив, когда водитель начал его или его время прошло.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.archive.schemas import (
    ArchivePerson,
    ArchiveTrip,
    DriverTotals,
    Summary,
    Totals,
    VenueTotals,
)
from app.core import clock
from app.core.errors import DomainError
from app.core.storage import Storage
from app.directory.drivers_service import display_plate
from app.directory.models import Employee, Vehicle, Venue
from app.dispatch.models import Plan, PlanTrip, PlanTripStop
from app.identity.models import User
from app.shifts.models import NightRequestItem
from app.trips.gps import fill_tracks
from app.trips.models import TripRun, TripRunPerson

MAX_DAYS = 92
PHOTO_DAYS = 90


def check_period(start: date, end: date) -> None:
    if end < start:
        raise DomainError("bad_period", "Конец периода раньше начала", status_code=422)
    if (end - start).days >= MAX_DAYS:
        raise DomainError("period_too_long", f"Не больше {MAX_DAYS} дней за раз", status_code=422)


@dataclass
class Row:
    """Рейс архива: строка плана, рейс в работе или оба (хотя бы одно есть)."""

    day: date
    trip: PlanTrip | None
    run: TripRun | None

    def _of(self, plan: str, work: str) -> Any:
        return getattr(self.trip, plan) if self.trip else getattr(self.run, work)

    @property
    def run_id(self) -> uuid.UUID:
        return self._of("run_id", "id")  # type: ignore[no-any-return]

    @property
    def label(self) -> str:
        return self._of("label", "label")  # type: ignore[no-any-return]

    @property
    def venue_id(self) -> uuid.UUID:
        return self._of("venue_id", "venue_id")  # type: ignore[no-any-return]

    @property
    def meeting_at(self) -> Any:
        return self._of("ready_at", "meeting_at")

    @property
    def driver(self) -> uuid.UUID | None:
        """Кто реально вёл: у начатого рейса — водитель рейса, иначе — по плану."""
        if self.run is not None and self.run.step and self.run.driver_id:
            return self.run.driver_id
        return self._of("driver_id", "driver_id")  # type: ignore[no-any-return]


async def _plans(db: AsyncSession, start: date, end: date) -> list[Plan]:
    """Последний опубликованный окончательный план каждой смены."""
    newest = (
        select(Plan.shift_date, func.max(Plan.version).label("v"))
        .where(
            Plan.shift_date.between(start, end),
            Plan.kind == "final",
            Plan.status == "published",
        )
        .group_by(Plan.shift_date)
        .subquery()
    )
    return list(
        await db.scalars(
            select(Plan).join(
                newest, (Plan.shift_date == newest.c.shift_date) & (Plan.version == newest.c.v)
            )
        )
    )


async def trips(
    db: AsyncSession,
    start: date,
    end: date,
    *,
    driver_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> list[ArchiveTrip]:
    check_period(start, end)
    now = clock.utcnow()
    plans = await _plans(db, start, end)
    shift_of = {p.id: p.shift_date for p in plans}
    stmt = select(PlanTrip).where(PlanTrip.plan_id.in_(list(shift_of)))
    if venue_id:
        stmt = stmt.where(PlanTrip.venue_id == venue_id)
    planned = list(await db.scalars(stmt))

    runs_stmt = select(TripRun).where(TripRun.shift_date.between(start, end))
    if venue_id:
        runs_stmt = runs_stmt.where(TripRun.venue_id == venue_id)
    runs = {r.id: r for r in await db.scalars(runs_stmt)}

    rows: list[Row] = []
    in_plan = set()
    for t in planned:
        in_plan.add(t.run_id)
        run = runs.get(t.run_id)
        if (run is not None and run.step) or t.arrive_at <= now:
            rows.append(Row(shift_of[t.plan_id], t, run))
    for run in runs.values():
        if run.id not in in_plan and run.step:
            rows.append(Row(run.shift_date, None, run))

    if driver_id:
        rows = [r for r in rows if r.driver == driver_id]
    if not rows:
        return []

    stops: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for trip_id, item, name in await db.execute(
        select(PlanTripStop.trip_id, PlanTripStop.item_id, Employee.full_name)
        .join(NightRequestItem, NightRequestItem.id == PlanTripStop.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(PlanTripStop.trip_id.in_([r.trip.id for r in rows if r.trip]))
        .order_by(PlanTripStop.seq)
    ):
        stops[trip_id].append((item, name))
    run_ids = [r.run.id for r in rows if r.run]
    await fill_tracks(db, [r.run for r in rows if r.run])
    marks: dict[uuid.UUID, dict[uuid.UUID, tuple[str, TripRunPerson]]] = defaultdict(dict)
    for p, name in await db.execute(
        select(TripRunPerson, Employee.full_name)
        .join(NightRequestItem, NightRequestItem.id == TripRunPerson.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(TripRunPerson.run_id.in_(run_ids))
    ):
        marks[p.run_id][p.item_id] = (name, p)

    venue_ids = {r.venue_id for r in rows}
    venues = {v.id: v.name for v in await db.scalars(select(Venue).where(Venue.id.in_(venue_ids)))}
    driver_ids = {r.driver for r in rows if r.driver}
    names = {
        u.id: u.full_name for u in await db.scalars(select(User).where(User.id.in_(driver_ids)))
    }
    cars = {
        c.driver_id: f"{c.make_model}, {c.color}, {display_plate(c.plate)}"
        for c in await db.scalars(select(Vehicle).where(Vehicle.driver_id.in_(driver_ids)))
    }

    out = []
    for row in rows:
        trip, run, d = row.trip, row.run, row.driver
        mark = marks.get(run.id, {}) if run else {}
        if trip is not None:
            people = [
                ArchivePerson(
                    item_id=i,
                    full_name=n,
                    came=mark[i][1].came if i in mark else None,
                    dropped_at=mark[i][1].dropped_at if i in mark else None,
                    drop_source=mark[i][1].drop_source if i in mark else None,
                )
                for i, n in stops[trip.id]
            ]
        else:
            people = [
                ArchivePerson(
                    item_id=i,
                    full_name=n,
                    came=p.came,
                    dropped_at=p.dropped_at,
                    drop_source=p.drop_source,
                )
                for i, (n, p) in mark.items()
            ]
        out.append(
            ArchiveTrip(
                shift_date=row.day,
                run_id=row.run_id,
                label=row.label,
                venue_id=row.venue_id,
                venue_name=venues.get(row.venue_id, ""),
                driver_id=d,
                driver_name=names.get(d) if d else None,
                car=cars.get(d) if d else None,
                meeting_at=row.meeting_at,
                planned_end_at=trip.end_at if trip else None,
                distance_m=trip.distance_m if trip else None,
                track_m=run.track_m if run else None,
                step=run.step if run else None,
                heading_at=run.heading_at if run else None,
                arrived_at=run.arrived_at if run else None,
                departed_at=run.departed_at if run else None,
                finished_at=run.finished_at if run else None,
                by_admin=run.by_admin if run else False,
                people=people,
            )
        )
    out.sort(key=lambda x: (x.shift_date, x.meeting_at, x.label), reverse=True)
    return out


def km_of(t: ArchiveTrip) -> int:
    return t.track_m if t.track_m is not None else (t.distance_m or 0)


def totals(items: list[ArchiveTrip]) -> dict[str, Any]:
    return {
        "trips": len(items),
        "done": sum(t.step == "done" for t in items),
        "cancelled": sum(t.step == "cancelled" for t in items),
        "not_marked": sum(t.step is None for t in items),
        "people_planned": sum(len(t.people) for t in items),
        "people_came": sum(p.came is True for t in items for p in t.people),
        # По треку, где он есть; иначе по плану.
        "distance_km": round(sum(km_of(t) for t in items) / 1000, 1),
    }


def summary(items: list[ArchiveTrip]) -> Summary:
    def group(key: Callable[[ArchiveTrip], Any]) -> dict[Any, list[ArchiveTrip]]:
        out: dict[Any, list[ArchiveTrip]] = defaultdict(list)
        for t in items:
            if key(t) is not None:
                out[key(t)].append(t)
        return out

    by_driver = group(lambda t: t.driver_id)
    by_venue = group(lambda t: t.venue_id)
    return Summary(
        total=Totals(**totals(items)),
        drivers=sorted(
            (
                DriverTotals(driver_id=k, full_name=v[0].driver_name or "", **totals(v))
                for k, v in by_driver.items()
            ),
            key=lambda x: (-x.trips, x.full_name),
        ),
        venues=sorted(
            (
                VenueTotals(venue_id=k, name=v[0].venue_name, **totals(v))
                for k, v in by_venue.items()
            ),
            key=lambda x: (-x.trips, x.name),
        ),
    )


async def forget_old_photos(db: AsyncSession, storage: Storage) -> int:
    """Фото с места хранятся 90 дней (доказательство при споре), потом удаляются."""
    border = clock.utcnow().date() - timedelta(days=PHOTO_DAYS)
    old = list(
        await db.scalars(
            select(TripRun).where(TripRun.shift_date < border, TripRun.photo_key.is_not(None))
        )
    )
    keys = [r.photo_key for r in old if r.photo_key]
    for r in old:
        r.photo_key = None
    await db.commit()
    for key in keys:
        await storage.delete(key)
    return len(keys)


def not_found() -> DomainError:
    return DomainError("not_found", "Не найдено", status_code=status.HTTP_404_NOT_FOUND)
