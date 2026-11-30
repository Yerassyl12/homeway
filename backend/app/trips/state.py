"""Шаги рейсов для планирования: только чтение, без зависимостей от dispatch."""

import uuid
from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.trips.models import TripRun
from app.trips.steps import OVER

Steps = dict[uuid.UUID, str]


async def steps_of(db: AsyncSession, run_ids: Iterable[uuid.UUID]) -> Steps:
    rows = await db.execute(
        select(TripRun.id, TripRun.step).where(
            TripRun.id.in_(list(run_ids)), TripRun.step.is_not(None)
        )
    )
    return {run_id: step for run_id, step in rows if step}


async def any_started(db: AsyncSession, shift_date: date) -> bool:
    found = await db.scalar(
        select(TripRun.id)
        .where(TripRun.shift_date == shift_date, TripRun.step.is_not(None))
        .limit(1)
    )
    return found is not None


def is_started(step: str | None, by_plan: bool) -> bool:
    """Начался ли рейс: по нажатиям, а если их нет — по времени плана."""
    return step is not None or by_plan


def is_finished(step: str | None, by_plan: bool) -> bool:
    return step in OVER if step else by_plan
