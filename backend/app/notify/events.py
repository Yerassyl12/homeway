"""Когда и что сообщать. Решено 2026-12-05: всем, кто может получить уведомление."""

import uuid
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.directory.models import Venue, VenueAdmin
from app.dispatch.models import Plan, PlanTrip
from app.notify.service import hhmm, once, push
from app.shifts import rules
from app.shifts.models import NightRequest, NightRequestItem
from app.trips.models import TripRun

REMIND_BEFORE = timedelta(minutes=30)  # за полчаса до срока заведения
LEAVE_BEFORE = timedelta(minutes=30)  # «через ~15 минут выезжать»: ~15 минут дороги + 15 минут


async def _previous(db: AsyncSession, plan: Plan) -> Plan | None:
    return await db.scalar(
        select(Plan)
        .where(
            Plan.shift_date == plan.shift_date,
            Plan.kind == "final",
            Plan.status == "published",
            Plan.version < plan.version,
        )
        .order_by(Plan.version.desc())
        .limit(1)
    )


async def _trips(db: AsyncSession, plan_id: uuid.UUID) -> list[PlanTrip]:
    return list(
        await db.scalars(
            select(PlanTrip).where(PlanTrip.plan_id == plan_id).order_by(PlanTrip.arrive_at)
        )
    )


async def _venue_admins(
    db: AsyncSession, venue_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    out: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for venue_id, user_id in await db.execute(
        select(VenueAdmin.venue_id, VenueAdmin.user_id).where(VenueAdmin.venue_id.in_(venue_ids))
    ):
        out[venue_id].append(user_id)
    return out


async def plan_published(db: AsyncSession, plan: Plan) -> None:
    """Опубликован план (или новая версия): водителям — их рейсы, заведениям — машины готовы."""
    from app.trips.service import _differences  # trips зависит от dispatch, не наоборот

    prev = await _previous(db, plan)
    now_trips = await _trips(db, plan.id)
    old_trips = await _trips(db, prev.id) if prev else []
    drivers = {t.driver_id for t in [*now_trips, *old_trips] if t.driver_id}
    for driver_id in drivers:
        mine = [t for t in now_trips if t.driver_id == driver_id]
        if prev is None:
            if mine:
                venue = await db.get_one(Venue, mine[0].venue_id)
                await push(
                    db,
                    [driver_id],
                    f"У вас рейсов на ночь: {len(mine)}",
                    f"Первый: на точке в {hhmm(mine[0].arrive_at)}, {venue.name}",
                    "plan",
                )
            continue
        lines = await _differences(db, prev.id, plan.id, driver_id)
        if lines:
            await push(db, [driver_id], "План изменился", "\n".join(lines[:4]), "plan")

    def sign(trips: list[PlanTrip]) -> dict[uuid.UUID, set[tuple[object, ...]]]:
        out: dict[uuid.UUID, set[tuple[object, ...]]] = defaultdict(set)
        for t in trips:
            out[t.venue_id].add((t.run_id, t.driver_id, t.ready_at))
        return out

    now_sign, old_sign = sign(now_trips), sign(old_trips)
    changed = {v for v in {*now_sign, *old_sign} if now_sign.get(v) != old_sign.get(v)}
    admins = await _venue_admins(db, changed)
    for venue_id in changed:
        title = "Машины на сегодня готовы" if prev is None else "Машины на сегодня изменились"
        await push(
            db,
            admins.get(venue_id, []),
            title,
            "Откройте «Смена» и отправьте сотрудникам ссылки — там видно машину и время.",
            "shift",
        )


async def reminders(db: AsyncSession) -> int:
    """Раз в минуту: напомнить заведениям о сроках и водителям о выезде. Каждое — один раз."""
    now = clock.utcnow()
    day = rules.current_shift(now)
    sent = 0
    answer, listing = rules.answer_deadline(day), rules.list_deadline(day)
    if answer - REMIND_BEFORE <= now < answer:
        silent = select(NightRequest.venue_id).where(
            NightRequest.shift_date == day, NightRequest.answered_at.is_not(None)
        )
        venues = set(
            await db.scalars(
                select(Venue.id).where(Venue.is_active.is_(True), Venue.id.not_in(silent))
            )
        )
        for venue_id, users in (await _venue_admins(db, venues)).items():
            if await once(db, f"answer:{day}:{venue_id}"):
                sent += await push(
                    db,
                    users,
                    "Нужна ли развозка сегодня?",
                    f"Ответьте до {hhmm(answer)} в приложении.",
                    "shift",
                )
    if listing - REMIND_BEFORE <= now < listing:
        has_items = (
            select(NightRequest.venue_id)
            .join(NightRequestItem, NightRequestItem.request_id == NightRequest.id)
            .where(NightRequest.shift_date == day, NightRequestItem.cancelled_at.is_(None))
        )
        venues = set(
            await db.scalars(
                select(NightRequest.venue_id).where(
                    NightRequest.shift_date == day,
                    NightRequest.needed.is_(True),
                    NightRequest.venue_id.not_in(has_items),
                )
            )
        )
        for venue_id, users in (await _venue_admins(db, venues)).items():
            if await once(db, f"list:{day}:{venue_id}"):
                sent += await push(
                    db,
                    users,
                    "Кого везти сегодня?",
                    f"Отметьте людей и время до {hhmm(listing)}.",
                    "shift",
                )
    plan = await db.scalar(
        select(Plan)
        .where(Plan.shift_date == day, Plan.kind == "final", Plan.status == "published")
        .order_by(Plan.version.desc())
        .limit(1)
    )
    if plan is not None:
        started = set(await db.scalars(select(TripRun.id).where(TripRun.step.is_not(None))))
        for t in await _trips(db, plan.id):
            if t.driver_id is None or t.run_id in started:
                continue
            if t.arrive_at - LEAVE_BEFORE <= now < t.arrive_at and await once(
                db, f"leave:{t.run_id}"
            ):
                sent += await push(
                    db,
                    [t.driver_id],
                    "Скоро выезжать",
                    f"Рейс {t.label}: на точке в {hhmm(t.arrive_at)}. Нажмите «Еду на точку».",
                    "plan",
                )
    await db.commit()
    return sent
