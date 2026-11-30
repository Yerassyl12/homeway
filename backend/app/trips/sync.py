"""Новая версия плана: рейсы в работе не теряют шаги, переданный рейс начинает новый водитель."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dispatch.models import Plan, PlanTrip
from app.trips.models import TripRun


async def sync(db: AsyncSession, plan: Plan) -> None:
    trips = {t.run_id: t for t in await db.scalars(select(PlanTrip).filter_by(plan_id=plan.id))}
    for run in await db.scalars(
        select(TripRun).where(TripRun.id.in_(list(trips))).with_for_update()
    ):
        t = trips[run.id]
        if run.step in ("done", "cancelled"):
            continue
        if run.driver_id != t.driver_id and run.step in ("heading", "waiting"):
            # Людей ещё не забрали — новый водитель едет с начала. Что нажал прежний, есть в
            # trip_events. «Везёт» не трогаем: люди уже в машине.
            run.step = run.heading_at = run.arrived_at = run.photo_key = None
            run.stopped_at = run.stop_reason = None
            run.by_admin = False
        run.driver_id, run.label, run.meeting_at = t.driver_id, t.label, t.ready_at
    await db.flush()
