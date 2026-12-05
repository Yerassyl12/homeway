"""Ход рейса: нажатия водителя, фото, «Мои рейсы», управление админа, живая смена."""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError
from app.core.storage import Storage
from app.directory.models import DriverProfile, Employee, Venue
from app.directory.photos import process_photo
from app.dispatch import service as plans
from app.dispatch.builder import load
from app.dispatch.engine.model import Key, Travel
from app.dispatch.models import Plan, PlanTrip, PlanTripStop
from app.geo.schemas import Point
from app.identity.models import Role, User
from app.identity.phone import normalize_phone
from app.routing.provider import RoutingProvider, RoutingUnavailable
from app.shifts import rules
from app.shifts.models import NightRequestItem
from app.shifts.rules import ALMATY
from app.trips import runs, steps
from app.trips.models import CompanySettings, PlanAck, TripEvent, TripRun, TripRunPerson
from app.trips.schemas import (
    AlertOut,
    ContactOut,
    EventIn,
    EventOut,
    EventsIn,
    LiveOut,
    LivePersonOut,
    LiveRunOut,
    MyShiftOut,
    MyStopOut,
    MyTripOut,
    StepIn,
)

PLACEHOLDER_PHONE = "+77000000000"
GRACE = timedelta(minutes=2)  # не дёргаем админа из-за минуты


def not_found() -> DomainError:
    return DomainError("trip_not_found", "Рейс не найден", status_code=404)


def hhmm(moment: datetime) -> str:
    return moment.astimezone(ALMATY).strftime("%H:%M")


async def published(db: AsyncSession, day: date) -> Plan | None:
    return await plans.latest(db, day, plans.FINAL, "published")


async def current_trip(db: AsyncSession, run_id: uuid.UUID) -> tuple[PlanTrip, Plan] | None:
    """Рейс в действующем (последнем опубликованном) плане."""
    row = (
        await db.execute(
            select(PlanTrip, Plan)
            .join(Plan, Plan.id == PlanTrip.plan_id)
            .where(PlanTrip.run_id == run_id, Plan.status == "published")
            .order_by(Plan.version.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    trip, plan = row
    newest = await published(db, plan.shift_date)
    return (trip, plan) if newest is not None and newest.id == plan.id else None


async def mark(
    db: AsyncSession, run: TripRun, people: list[uuid.UUID], came: list[uuid.UUID]
) -> None:
    for item in people:
        row = await db.get(TripRunPerson, (run.id, item))
        if row is None:
            db.add(TripRunPerson(run_id=run.id, item_id=item, came=item in came))
        else:
            row.came = item in came
    await db.flush()


# --- Нажатия водителя --------------------------------------------------------------------------


async def events(db: AsyncSession, *, driver: User, data: EventsIn, ip: str) -> list[EventOut]:
    # Две пачки одного водителя — по очереди.
    await db.get(User, driver.id, with_for_update=True)
    now = clock.utcnow()
    out = []
    for e in data.events:
        seen = await db.get(TripEvent, e.id)
        if seen is not None:
            if seen.actor_id != driver.id:
                out.append(EventOut(id=e.id, accepted=False, code="trip_not_found"))
                continue
            out.append(_result(seen))
            continue
        at = steps.real_time(e.at, data.sent_at, now)
        row = TripEvent(
            id=e.id,
            run_id=e.run_id,
            actor_id=driver.id,
            kind=e.kind,
            phone_at=e.at,
            at=at,
            received_at=now,
        )
        try:
            await _apply(db, driver, e, at, ip)
        except steps.StepError as exc:
            row.error, row.message = exc.code, exc.message
        db.add(row)
        await db.flush()
        out.append(_result(row))
    await db.commit()
    return out


def _result(row: TripEvent) -> EventOut:
    return EventOut(id=row.id, accepted=row.error is None, code=row.error, message=row.message)


async def _apply(db: AsyncSession, driver: User, e: EventIn, at: datetime, ip: str) -> None:
    found = await current_trip(db, e.run_id)
    if found is None or found[0].driver_id != driver.id:
        # Был ли этот рейс когда-нибудь его? Чужой — 404, свой — понятное объяснение.
        mine = await db.scalar(
            select(PlanTrip.id)
            .join(Plan, Plan.id == PlanTrip.plan_id)
            .where(
                PlanTrip.run_id == e.run_id,
                PlanTrip.driver_id == driver.id,
                Plan.status == "published",
            )
            .limit(1)
        )
        if mine is None:
            raise steps.StepError("trip_not_found", "Рейс не найден")
        text = "Этого рейса в плане больше нет"
        if found is not None:
            text = "Этот рейс передан другому водителю"
        raise steps.StepError("trip_moved", text)
    trip, plan = found
    run = await runs.ensure(db, trip, plan.shift_date)
    if e.kind == "stop":
        run.stopped_at, run.stop_reason = at, e.reason or "Причина не указана"
        payload: dict[str, object] = {"label": trip.label, "reason": run.stop_reason}
        await plans.log(db, driver, "trip.stopped", "trip_run", run.id, payload, ip)
        return
    people = await runs.items_of(db, trip.id)
    if _late_fact(run, e, at):
        if e.kind == "depart":
            await _fill_marks(db, run, people, e.came)
        return
    if e.kind == "head":
        await _close_previous(db, driver, plan, run, at)
    facts = steps.Facts(run.step, run.meeting_at, run.photo_key is not None, frozenset(people))
    came = [i for i in e.came if i in people]
    steps.check_driver(facts, e.kind, at, came)
    if e.kind == "nobody":
        await mark(db, run, people, [])
        n = await runs.cancel(db, run, trip_id=trip.id, actor=driver)
        run.finished_at = at
        info: dict[str, object] = {"label": trip.label, "n": n}
        await plans.log(db, driver, "plan.nobody_came", "plan_trip", trip.id, info, ip)
    else:
        if e.kind == "depart":
            await mark(db, run, people, came)
        if e.kind == "finish":
            from app.trips import drops  # drops использует этот модуль

            await drops.close(db, run, trip.id, at, "driver")  # запасная кнопка: довёз сам
        target = steps.TARGET[e.kind]
        run.step = target
        setattr(run, steps.TIME[target], at)
    run.stopped_at = run.stop_reason = None  # едет дальше


def _late_fact(run: TripRun, e: EventIn, at: datetime) -> bool:
    """Админ уже передвинул рейс дальше: старое нажатие дополняет время, решение не отменяет."""
    if not run.by_admin or e.kind not in steps.TARGET:
        return False
    target = steps.TARGET[e.kind]
    if steps.level(target) > steps.level(run.step) or run.step == "cancelled":
        return False
    field = steps.TIME[target]
    if getattr(run, field) is None:
        setattr(run, field, at)
    return True


async def _fill_marks(
    db: AsyncSession, run: TripRun, people: list[uuid.UUID], came: list[uuid.UUID]
) -> None:
    known = await db.scalar(
        select(TripRunPerson.item_id).where(TripRunPerson.run_id == run.id).limit(1)
    )
    if known is None:
        await mark(db, run, people, came)


async def _close_previous(
    db: AsyncSession, driver: User, plan: Plan, run: TripRun, at: datetime
) -> None:
    """Одновременно идёт один рейс. Забыл «Рейс завершён» — прошлый закрывается сам."""
    for other in await db.scalars(
        select(TripRun).where(
            TripRun.driver_id == driver.id,
            TripRun.shift_date == plan.shift_date,
            TripRun.id != run.id,
            TripRun.step.in_(steps.ACTIVE),
        )
    ):
        found = await current_trip(db, other.id)
        if found is None or found[0].driver_id != driver.id:
            continue
        if other.step != "driving":
            raise steps.StepError("one_active", f"Сначала закончите рейс {other.label}")
        from app.trips import drops  # drops использует этот модуль

        await drops.close(db, other, found[0].id, at, "unconfirmed")  # забыл «Рейс завершён»
        other.step, other.finished_at = "done", at


async def save_photo(
    db: AsyncSession, *, driver: User, run_id: uuid.UUID, data: bytes, storage: Storage
) -> None:
    run = await db.get(TripRun, run_id, with_for_update=True, populate_existing=True)
    found = await current_trip(db, run_id)
    if run is None or found is None or found[0].driver_id != driver.id:
        raise not_found()
    if run.step in (None, "heading"):
        raise plans.conflict("wrong_step", "Фото — после «Я на месте»")
    old = run.photo_key
    run.photo_key = await storage.save(process_photo(data), suffix="jpg")
    await db.commit()
    if old:
        await storage.delete(old)


async def read_photo(db: AsyncSession, *, user: User, run_id: uuid.UUID, storage: Storage) -> bytes:
    run = await db.get(TripRun, run_id)
    allowed = user.role == Role.COMPANY_ADMIN or (run is not None and run.driver_id == user.id)
    if run is None or run.photo_key is None or not allowed:
        raise DomainError("photo_not_found", "Фото нет", status_code=404)
    return await storage.read(run.photo_key)


# --- Мои рейсы ----------------------------------------------------------------------------------


@dataclass
class Seen:
    """Рейс глазами водителя: по этому видно, что изменилось."""

    label: str
    arrive_at: datetime
    people: list[tuple[uuid.UUID, str]]


async def _seen(db: AsyncSession, plan_id: uuid.UUID, driver_id: uuid.UUID) -> dict[Any, Seen]:
    out: dict[Any, Seen] = {}
    rows = await db.execute(
        select(PlanTrip, PlanTripStop.item_id, Employee.full_name)
        .join(PlanTripStop, PlanTripStop.trip_id == PlanTrip.id)
        .join(NightRequestItem, NightRequestItem.id == PlanTripStop.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(PlanTrip.plan_id == plan_id, PlanTrip.driver_id == driver_id)
        .order_by(PlanTrip.arrive_at, PlanTripStop.seq)
    )
    for t, item, name in rows:
        out.setdefault(t.run_id, Seen(t.label, t.arrive_at, [])).people.append((item, name))
    return out


async def _differences(
    db: AsyncSession, old_id: uuid.UUID, new_id: uuid.UUID, driver_id: uuid.UUID
) -> list[str]:
    old, new = await _seen(db, old_id, driver_id), await _seen(db, new_id, driver_id)
    out = [f"Рейс {t.label} снят с вас" for k, t in old.items() if k not in new]
    for k, t in new.items():
        if k not in old:
            out.append(f"Новый рейс {t.label}: на точке в {hhmm(t.arrive_at)}")
            continue
        was, parts = old[k], []
        if hhmm(was.arrive_at) != hhmm(t.arrive_at):
            parts.append(f"на точке в {hhmm(t.arrive_at)} (было {hhmm(was.arrive_at)})")
        parts += [f"добавлен {n}" for i, n in t.people if i not in dict(was.people)]
        parts += [f"убран {n}" for i, n in was.people if i not in dict(t.people)]
        if not parts and was.people != t.people:
            parts.append("порядок высадки: " + " → ".join(n for _, n in t.people))
        if parts:
            out.append(f"Рейс {t.label}: {', '.join(parts)}")
    return out


async def my_shift(db: AsyncSession, *, driver: User, day: date) -> MyShiftOut:
    plan = await published(db, day)
    if plan is None:
        count = (await plans.promised(db, day)).get(driver.id)
        return MyShiftOut(
            shift_date=day,
            trips_count=count,
            published=False,
            version=None,
            plan_id=None,
            needs_ack=False,
            changes=[],
            trips=[],
        )
    rows = list(
        await db.execute(
            select(PlanTrip, Venue)
            .join(Venue, Venue.id == PlanTrip.venue_id)
            .where(PlanTrip.plan_id == plan.id, PlanTrip.driver_id == driver.id)
            .order_by(PlanTrip.arrive_at)
        )
    )
    ids = [t.run_id for t, _ in rows]
    work = {r.id: r for r in await db.scalars(select(TripRun).where(TripRun.id.in_(ids)))}
    came = await _marks(db, ids)
    rows_of = await _rows(db, ids)
    stops: dict[uuid.UUID, list[MyStopOut]] = {}
    run_of = {t.id: t.run_id for t, _ in rows}
    for stop, item, e in await db.execute(
        select(PlanTripStop, NightRequestItem, Employee)
        .join(NightRequestItem, NightRequestItem.id == PlanTripStop.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(PlanTripStop.trip_id.in_(list(run_of)))
        .order_by(PlanTripStop.seq)
    ):
        run = work.get(run_of[stop.trip_id])
        active = run is not None and run.step in steps.ACTIVE
        note = item.override_note if item.override_lat is not None else e.home_note
        stops.setdefault(stop.trip_id, []).append(
            MyStopOut(
                item_id=item.id,
                full_name=e.full_name,
                phone=e.phone if active else None,
                point=Point(lat=stop.lat, lon=stop.lon),
                note=note,
                eta=stop.eta,
                came=came.get((run_of[stop.trip_id], item.id)),
                dropped_at=(r := rows_of.get((run_of[stop.trip_id], item.id))) and r.dropped_at,
                drop_source=r.drop_source if r else None,
            )
        )
    trips = []
    for t, v in rows:
        run = work.get(t.run_id)
        trips.append(
            MyTripOut(
                run_id=t.run_id,
                label=t.label,
                venue_name=v.name,
                pickup=Point(lat=v.pickup_lat, lon=v.pickup_lon),
                pickup_note=v.pickup_note,
                arrive_at=t.arrive_at,
                meeting_at=t.ready_at,
                wait_until=t.ready_at + steps.WAIT,
                end_at=t.end_at,
                step=run.step if run else None,
                has_photo=run is not None and run.photo_key is not None,
                by_admin=run is not None and run.by_admin,
                stopped=run is not None and run.stopped_at is not None,
                stops=stops.get(t.id, []),
            )
        )
    ack = await db.get(PlanAck, (day, driver.id), populate_existing=True)
    changes: list[str] = []
    if ack is not None and ack.plan_id != plan.id:
        changes = await _differences(db, ack.plan_id, plan.id, driver.id)
    return MyShiftOut(
        shift_date=day,
        trips_count=len(trips),
        published=True,
        version=plan.version,
        plan_id=plan.id,
        needs_ack=ack is None or bool(changes),
        changes=changes,
        trips=trips,
    )


async def _marks(
    db: AsyncSession, run_ids: list[uuid.UUID]
) -> dict[tuple[uuid.UUID, uuid.UUID], bool]:
    rows = await _rows(db, run_ids)
    return {k: p.came for k, p in rows.items()}


async def _rows(
    db: AsyncSession, run_ids: list[uuid.UUID]
) -> dict[tuple[uuid.UUID, uuid.UUID], TripRunPerson]:
    return {
        (p.run_id, p.item_id): p
        for p in await db.scalars(select(TripRunPerson).where(TripRunPerson.run_id.in_(run_ids)))
    }


async def ack(db: AsyncSession, *, driver: User, day: date, plan_id: uuid.UUID) -> None:
    plan = await published(db, day)
    if plan is None or plan.id != plan_id:
        raise plans.conflict("plan_replaced", "План снова изменился — посмотрите новый")
    row = await db.get(PlanAck, (day, driver.id), with_for_update=True)
    if row is None:
        db.add(
            PlanAck(shift_date=day, driver_id=driver.id, plan_id=plan_id, acked_at=clock.utcnow())
        )
    else:
        row.plan_id, row.acked_at = plan_id, clock.utcnow()
    await db.commit()


# --- Админ компании -----------------------------------------------------------------------------


async def admin_step(
    db: AsyncSession, *, actor: User, trip_id: uuid.UUID, data: StepIn, ip: str
) -> None:
    """Админ компании умеет всё: любой шаг, без таймера и фото, в том числе назад."""
    trip = await db.get(PlanTrip, trip_id)
    found = await current_trip(db, trip.run_id) if trip else None
    if trip is None or found is None:
        raise not_found()
    trip, plan = found
    run = await runs.ensure(db, trip, plan.shift_date)
    people = await runs.items_of(db, trip.id)
    now = clock.utcnow()
    was = run.step
    if was == "cancelled" and data.action != "nobody":
        await runs.restore(db, run)
        run.finished_at = None
    if data.action == "back":
        run.step = steps.back(was)
        _forget(run)
    elif data.action == "nobody":
        if was != "cancelled":
            await runs.cancel(db, run, trip_id=trip.id, actor=actor)
    else:
        run.step = steps.TARGET[data.action]
        _forget(run)
        if data.action == "finish":
            from app.trips import drops  # drops использует этот модуль

            await drops.close(db, run, trip.id, now, "admin")
        field = steps.TIME[run.step]
        if getattr(run, field) is None:
            setattr(run, field, now)
    if data.came is not None:
        await mark(db, run, people, data.came)
    run.by_admin = run.step is not None
    run.stopped_at = run.stop_reason = None
    payload: dict[str, object] = {"label": trip.label, "was": was, "now": run.step}
    await plans.log(db, actor, "trip.step_by_admin", "trip_run", run.id, payload, ip)
    await db.commit()


def _forget(run: TripRun) -> None:
    """Время шагов, которые теперь впереди, больше не верно."""
    for step in steps.ORDER:
        if steps.level(step) > steps.level(run.step):
            setattr(run, steps.TIME[step], None)


async def resolve_stop(db: AsyncSession, *, actor: User, run_id: uuid.UUID, ip: str) -> None:
    run = await db.get(TripRun, run_id, with_for_update=True, populate_existing=True)
    if run is None:
        raise not_found()
    if run.stopped_at is not None:
        payload: dict[str, object] = {"label": run.label, "reason": run.stop_reason or ""}
        run.stopped_at = run.stop_reason = None
        await plans.log(db, actor, "trip.stop_resolved", "trip_run", run.id, payload, ip)
        await db.commit()


async def live(db: AsyncSession, routing: RoutingProvider, day: date) -> LiveOut:
    plan = await published(db, day)
    if plan is None:
        return LiveOut(runs=[], alerts=[], not_seen=[])
    trips = list(
        await db.scalars(
            select(PlanTrip).where(PlanTrip.plan_id == plan.id).order_by(PlanTrip.arrive_at)
        )
    )
    ids = [t.run_id for t in trips]
    work = {r.id: r for r in await db.scalars(select(TripRun).where(TripRun.id.in_(ids)))}
    came = await _marks(db, ids)
    live_rows = await _rows(db, ids)
    stops: dict[uuid.UUID, list[PlanTripStop]] = {}
    for s in await db.scalars(
        select(PlanTripStop)
        .where(PlanTripStop.trip_id.in_([t.id for t in trips]))
        .order_by(PlanTripStop.seq)
    ):
        stops.setdefault(s.trip_id, []).append(s)
    names = {
        u.id: u.full_name
        for u in await db.scalars(
            select(User).where(User.id.in_({t.driver_id for t in trips if t.driver_id}))
        )
    }
    out = []
    for t in trips:
        r = work.get(t.run_id)
        out.append(
            LiveRunOut(
                driver_id=t.driver_id,
                trip_id=t.id,
                run_id=t.run_id,
                label=t.label,
                arrive_at=t.arrive_at,
                step=r.step if r else None,
                heading_at=r.heading_at if r else None,
                arrived_at=r.arrived_at if r else None,
                departed_at=r.departed_at if r else None,
                finished_at=r.finished_at if r else None,
                has_photo=r is not None and r.photo_key is not None,
                by_admin=r is not None and r.by_admin,
                people=[
                    LivePersonOut(
                        item_id=s.item_id,
                        came=came.get((t.run_id, s.item_id)),
                        dropped_at=(pr := live_rows.get((t.run_id, s.item_id))) and pr.dropped_at,
                        drop_source=pr.drop_source if pr else None,
                    )
                    for s in stops.get(t.id, [])
                ],
            )
        )
    alerts = [
        AlertOut(
            kind="stopped",
            run_id=t.run_id,
            text=f"{names.get(t.driver_id, 'Водитель')} не может продолжать рейс {t.label}: "  # type: ignore[arg-type]
            f"{r.stop_reason}",
        )
        for t in trips
        if (r := work.get(t.run_id)) is not None and r.stopped_at is not None
    ]
    alerts += await _late(db, routing, trips, work, stops, names)
    alerts += await _gps_lost(db, plan.shift_date, trips, work, names)
    return LiveOut(runs=out, alerts=alerts, not_seen=await _not_seen(db, plan, trips, names))


async def _gps_lost(
    db: AsyncSession,
    day: date,
    trips: list[PlanTrip],
    work: dict[uuid.UUID, TripRun],
    names: dict[uuid.UUID, str],
) -> list[AlertOut]:
    from app.trips import gps  # gps использует этот модуль

    out = []
    for t in trips:
        r = work.get(t.run_id)
        if r is None or r.step not in steps.ACTIVE or t.driver_id is None:
            continue
        last = await gps.last_point(db, t.driver_id, day)
        since = r.heading_at or clock.utcnow()
        quiet = clock.utcnow() - (last.at if last else since)
        if quiet > gps.LOST:
            minutes = int(quiet.total_seconds() // 60)
            out.append(
                AlertOut(
                    kind="gps",
                    run_id=t.run_id,
                    text=f"{names.get(t.driver_id, 'Водитель')}: GPS пропал {minutes} мин назад "
                    f"(рейс {t.label}) — позвоните водителю",
                )
            )
    return out


async def _not_seen(
    db: AsyncSession, plan: Plan, trips: list[PlanTrip], names: dict[uuid.UUID, str]
) -> list[str]:
    acks = {
        a.driver_id: a.plan_id
        for a in await db.scalars(select(PlanAck).where(PlanAck.shift_date == plan.shift_date))
    }
    out = []
    for driver_id, n in Counter(t.driver_id for t in trips if t.driver_id).items():
        seen = acks.get(driver_id)
        if n and seen != plan.id:
            if seen is None or await _differences(db, seen, plan.id, driver_id):
                out.append(names[driver_id])
    for driver_id, seen in acks.items():  # рейсы сняли все, а водитель об этом не знает
        if driver_id not in names and seen != plan.id:
            if await _differences(db, seen, plan.id, driver_id):
                user = await db.get_one(User, driver_id)
                out.append(user.full_name)
    return sorted(out)


async def _late(
    db: AsyncSession,
    routing: RoutingProvider,
    trips: list[PlanTrip],
    work: dict[uuid.UUID, TripRun],
    stops: dict[uuid.UUID, list[PlanTripStop]],
    names: dict[uuid.UUID, str],
) -> list[AlertOut]:
    """Задержки по нажатиям (GPS пока нет)."""
    now = clock.utcnow()
    routes: dict[uuid.UUID, list[PlanTrip]] = {}
    for t in trips:
        if t.driver_id:
            routes.setdefault(t.driver_id, []).append(t)
    drive = await _drives(db, routing, routes, stops)

    out: list[AlertOut] = []

    def alert(t: PlanTrip, text: str) -> None:
        out.append(AlertOut(kind="late", run_id=t.run_id, text=text))

    for driver_id, route in routes.items():
        name = names[driver_id]
        for i, t in enumerate(route):
            r = work.get(t.run_id)
            step = r.step if r else None
            if r is not None and r.stopped_at is not None:
                continue
            if step is None:
                before = work.get(route[i - 1].run_id) if i else None
                if before is not None and before.step in steps.ACTIVE:
                    continue  # ещё занят прошлым рейсом — о нём своё сообщение
                leave = t.arrive_at - timedelta(seconds=drive.get(t.id, 0))
                if leave + GRACE < now < t.end_at:
                    alert(
                        t,
                        f"{name}: пора выезжать на рейс {t.label} (на точке в "
                        f"{hhmm(t.arrive_at)}), «Еду на точку» не нажато",
                    )
            elif (
                step == "heading" and (behind := await _late_to_pickup(db, routing, t)) is not None
            ):
                alert(
                    t,
                    f"{name} опоздает к точке примерно на {behind} мин, рейс {t.label} "
                    f"(на точке в {hhmm(t.arrive_at)})",
                )
            elif step == "heading" and now > t.arrive_at + GRACE:
                alert(t, f"{name} ещё не на месте, рейс {t.label} (на точке в {hhmm(t.arrive_at)})")
            elif step == "waiting" and now > t.ready_at + steps.WAIT + GRACE:
                alert(t, f"{name} ещё не выехал с точки, рейс {t.label}")
            elif step == "driving" and r is not None and r.departed_at is not None:
                free = max(r.departed_at + (t.end_at - t.ready_at), now)
                following = [x for a, x in pairwise(route) if a.id == t.id]
                for x in following:
                    late = free + timedelta(seconds=drive.get(x.id, 0)) - x.arrive_at
                    if late > timedelta(0) and x.run_id not in work:
                        minutes = -(-int(late.total_seconds()) // 60)
                        alert(
                            x,
                            f"{name} задерживается на {minutes} мин к рейсу {x.label} "
                            f"(на точке в {hhmm(x.arrive_at)})",
                        )
    return out


async def _late_to_pickup(db: AsyncSession, routing: RoutingProvider, t: PlanTrip) -> int | None:
    """Едет к точке: успеет ли, по месту машины. None — успевает или GPS нет."""
    from app.trips import gps  # gps использует этот модуль

    if t.driver_id is None:
        return None
    point = await gps.last_point(db, t.driver_id, rules.current_shift(t.ready_at))
    now = clock.utcnow()
    if point is None or now - point.at > gps.LOST:
        return None
    venue = await db.get_one(Venue, t.venue_id)
    try:
        m = await routing.matrix(
            [Point(lat=point.lat, lon=point.lon)],
            [Point(lat=venue.pickup_lat, lon=venue.pickup_lon)],
        )
    except RoutingUnavailable:
        return None
    drive = m.durations_s[0][0]
    if drive is None:
        return None
    late = now + timedelta(seconds=drive) - t.arrive_at
    return -(-int(late.total_seconds()) // 60) if late > GRACE else None


async def _drives(
    db: AsyncSession,
    routing: RoutingProvider,
    routes: dict[uuid.UUID, list[PlanTrip]],
    stops: dict[uuid.UUID, list[PlanTripStop]],
) -> dict[uuid.UUID, int]:
    """Сколько ехать до точки каждого рейса: от прошлой высадки или от дома."""
    points: dict[Key, Point] = {
        v.id: Point(lat=v.pickup_lat, lon=v.pickup_lon)
        for v in await db.scalars(
            select(Venue).where(Venue.id.in_({t.venue_id for r in routes.values() for t in r}))
        )
    }
    for p in await db.scalars(select(DriverProfile).where(DriverProfile.user_id.in_(routes))):
        if p.home_lat is not None and p.home_lon is not None:
            points[p.user_id] = Point(lat=p.home_lat, lon=p.home_lon)
    pairs: dict[uuid.UUID, tuple[Key, Key]] = {}
    for driver_id, route in routes.items():
        start: Key = driver_id
        for t in route:
            pairs[t.id] = (start, t.venue_id)
            if stops.get(t.id):
                last = stops[t.id][-1]
                start = t.id
                points[start] = Point(lat=last.lat, lon=last.lon)
    sources = list({a for a, _ in pairs.values() if a in points})
    targets = list({b for _, b in pairs.values()})
    travel = Travel()
    try:
        await load(routing, travel, points, sources, targets)
    except RoutingUnavailable:
        return {}  # без дорог предупреждаем хотя бы по времени плана
    return {k: leg[0] for k, (a, b) in pairs.items() if (leg := travel.get(a, b)) is not None}


# --- Номер админа --------------------------------------------------------------------------------


async def get_contact(db: AsyncSession) -> ContactOut:
    row = await db.get(CompanySettings, 1, populate_existing=True)
    phone = row.contact_phone if row else PLACEHOLDER_PHONE
    return ContactOut(phone=phone, placeholder=phone == PLACEHOLDER_PHONE)


async def put_contact(db: AsyncSession, *, actor: User, phone: str, ip: str) -> ContactOut:
    number = normalize_phone(phone)
    row = await db.get(CompanySettings, 1, with_for_update=True)
    if row is None:
        db.add(CompanySettings(id=1, contact_phone=number))
    else:
        row.contact_phone = number
    info: dict[str, object] = {"phone": number}
    await plans.log(db, actor, "company.contact_changed", "company", actor.id, info, ip)
    await db.commit()
    return await get_contact(db)
