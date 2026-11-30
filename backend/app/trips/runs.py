"""Рейс в работе: завести, отменить («никто не вышел»), вернуть."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.dispatch.models import PlanTrip, PlanTripStop
from app.identity.models import User
from app.shifts.models import NightRequestItem
from app.trips.models import TripRun


async def ensure(db: AsyncSession, trip: PlanTrip, shift_date: date) -> TripRun:
    run = await db.get(TripRun, trip.run_id, with_for_update=True, populate_existing=True)
    if run is None:
        run = TripRun(
            id=trip.run_id,
            shift_date=shift_date,
            driver_id=trip.driver_id,
            venue_id=trip.venue_id,
            label=trip.label,
            meeting_at=trip.ready_at,
            cancelled_items=[],
            by_admin=False,
        )
        db.add(run)
        await db.flush()
    run.driver_id, run.label, run.meeting_at = trip.driver_id, trip.label, trip.ready_at
    return run


async def items_of(db: AsyncSession, trip_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        await db.scalars(
            select(PlanTripStop.item_id)
            .where(PlanTripStop.trip_id == trip_id)
            .order_by(PlanTripStop.seq)
        )
    )


async def cancel(db: AsyncSession, run: TripRun, *, trip_id: uuid.UUID, actor: User) -> int:
    """«Никто не вышел»: люди снимаются с заявки, водитель свободен у заведения."""
    now = clock.utcnow()
    ids: list[str] = []
    for item in await db.scalars(
        select(NightRequestItem)
        .join(PlanTripStop, PlanTripStop.item_id == NightRequestItem.id)
        .where(PlanTripStop.trip_id == trip_id, NightRequestItem.cancelled_at.is_(None))
    ):
        item.cancelled_at, item.cancelled_by = now, actor.id
        ids.append(str(item.id))
    run.step, run.finished_at = "cancelled", now
    run.cancelled_items = ids
    await db.flush()
    return len(ids)


async def restore(db: AsyncSession, run: TripRun) -> None:
    """Админ вернул отменённый рейс: люди снова в заявке (если их не добавили заново)."""
    for raw in run.cancelled_items:
        item = await db.get(NightRequestItem, uuid.UUID(raw))
        if item is None or item.cancelled_at is None:
            continue
        again = await db.scalar(
            select(NightRequestItem.id).where(
                NightRequestItem.request_id == item.request_id,
                NightRequestItem.employee_id == item.employee_id,
                NightRequestItem.cancelled_at.is_(None),
            )
        )
        if again is None:
            item.cancelled_at = item.cancelled_by = None
            await db.flush()
    run.cancelled_items = []
