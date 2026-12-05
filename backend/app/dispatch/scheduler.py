"""Автозапуск: 18:00 — предварительный план, 21:00 — черновик окончательного.

Раз в минуту проверяет, не пора ли. Уже построено (в том числе админом вручную после срока) —
ничего не делает, поэтому перезапуск сервера и несколько процессов безопасны.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.archive import service as archive
from app.core import clock
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import DomainError
from app.core.storage import get_storage
from app.dispatch import service
from app.notify.events import reminders
from app.routing.cache import CachedRouting
from app.routing.deps import routing_for
from app.routing.provider import RoutingProvider
from app.shifts import rules
from app.trips import drops, gps

log = logging.getLogger("homeway.dispatch")
PERIOD_S = 60

MakeRouting = Callable[[AsyncSession], Awaitable[RoutingProvider]]


async def due(db: AsyncSession, now: datetime) -> tuple[date, str] | None:
    """Что пора построить: (смена, вид плана) или None."""
    day = rules.current_shift(now)
    if now >= rules.shift_end(day):  # pragma: no cover - current_shift уже следующая
        return None
    if now >= rules.list_deadline(day):
        plan = await service.latest(db, day, service.FINAL)
        if await service.edits_count(db, day):
            return None  # админ уже правит план руками — его работу не трогаем
        # Черновик, построенный заранее, в 21:00 пересобираем: список стал окончательным.
        if plan is None or (plan.status == "draft" and plan.built_at < rules.list_deadline(day)):
            return day, service.FINAL
    elif now >= rules.answer_deadline(day):
        plan = await service.latest(db, day, service.PRELIMINARY)
        if plan is None or plan.built_at < rules.answer_deadline(day):
            return day, service.PRELIMINARY
    return None


async def has_work(db: AsyncSession, day: date) -> bool:
    world = await service.read_world(db, day)
    return bool(world.expected or world.data.venues)


async def tick(db: AsyncSession, make_routing: MakeRouting) -> str | None:
    job = await due(db, clock.utcnow())
    if job is None or not await has_work(db, job[0]):
        return None
    day, kind = job
    build = service.build_preliminary if kind == service.PRELIMINARY else service.build_final_plan
    try:
        plan = await build(db, CachedRouting(await make_routing(db)), actor=None, shift_date=day)
    except DomainError as exc:  # нет сервера маршрутов, план уже строит админ — через минуту снова
        await db.rollback()
        log.warning("автоплан %s %s не построен: %s", kind, day, exc.message)
        return None
    log.info("автоплан %s %s построен, версия %s", kind, day, plan.version)
    return kind


async def housekeeping(db: AsyncSession, last: date | None) -> date:
    """Раз в сутки: удалить фото с места старше 90 дней."""
    today = clock.utcnow().date()
    if last != today:
        n = await archive.forget_old_photos(db, get_storage())
        points = await gps.forget_old_points(db)
        if n or points:
            log.info("удалено старых фото с места: %s, точек GPS: %s", n, points)
    return today


async def run() -> None:
    cleaned: date | None = None
    while True:
        try:
            async with (
                SessionLocal() as db,
                httpx.AsyncClient(timeout=get_settings().routing_timeout_s) as http,
            ):
                await tick(db, lambda session: routing_for(session, http))
                cleaned = await housekeeping(db, cleaned)
                await drops.close_forgotten(db)
                await reminders(db)
        except Exception:
            log.exception("автоплан: сбой, повтор через минуту")
        await asyncio.sleep(PERIOD_S)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(run()) if get_settings().dispatch_autorun else None
    yield
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
