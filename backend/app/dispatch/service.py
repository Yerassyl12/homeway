"""Построение, хранение и публикация плана смены."""

import hashlib
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from fastapi import status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core import clock
from app.core.config import get_settings
from app.core.errors import DomainError
from app.directory.models import DriverPreferredVenue, DriverProfile, Employee, Venue
from app.dispatch.builder import FinalPlan, build_final, load
from app.dispatch.engine.assign import shortage
from app.dispatch.engine.model import Driver, Key, Person, Rules, Travel, Trip
from app.dispatch.engine.ordering import cycle
from app.dispatch.engine.preliminary import preliminary
from app.dispatch.models import (
    DriverAssignment,
    Plan,
    PlanDraft,
    PlanDriverCount,
    PlanTrip,
    PlanTripStop,
    ShiftDriverTarget,
)
from app.dispatch.schemas import (
    AssignmentIn,
    AssignmentOut,
    MyShiftOut,
    PlanDriverOut,
    PlanOut,
    StopOut,
    TripOut,
    VenueTrips,
)
from app.geo.schemas import Point
from app.identity.models import Role, User
from app.routing.provider import RoutingProvider
from app.shifts import company_service, rules
from app.shifts.models import NightRequest, NightRequestItem
from app.shifts.schemas import ShiftInputOut

PRELIMINARY, FINAL = "preliminary", "final"


def conflict(code: str, message: str) -> DomainError:
    return DomainError(code, message, status_code=status.HTTP_409_CONFLICT)


def plan_not_found() -> DomainError:
    return DomainError("plan_not_found", "Плана ещё нет", status_code=status.HTTP_404_NOT_FOUND)


# --- Закрепление водителя -----------------------------------------------------------------


async def ensure_driver(db: AsyncSession, driver_id: uuid.UUID) -> User:
    user = await db.get(User, driver_id)
    if user is None or user.role != Role.DRIVER:
        raise DomainError(
            "driver_not_found", "Водитель не найден", status_code=status.HTTP_404_NOT_FOUND
        )
    return user


async def get_assignment(db: AsyncSession, driver_id: uuid.UUID) -> AssignmentOut:
    await ensure_driver(db, driver_id)
    row = await db.get(DriverAssignment, driver_id, populate_existing=True)
    venues = await db.scalars(
        select(DriverPreferredVenue.venue_id).where(DriverPreferredVenue.driver_id == driver_id)
    )
    return AssignmentOut(
        driver_id=driver_id,
        assigned=row is not None,
        venue_ids=sorted(venues, key=str),
        daily_trips=row.daily_trips if row else None,
        note=row.note if row else None,
    )


async def put_assignment(
    db: AsyncSession, *, actor: User, driver_id: uuid.UUID, data: AssignmentIn, ip: str
) -> AssignmentOut:
    before = await get_assignment(db, driver_id)
    wanted = set(data.venue_ids)
    known = set(await db.scalars(select(Venue.id).where(Venue.id.in_(wanted))))
    if wanted - known:
        raise DomainError(
            "venue_not_found",
            "Заведение не найдено",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if await db.get(DriverProfile, driver_id) is None:
        db.add(DriverProfile(user_id=driver_id))
        await db.flush()
    row = await db.get(DriverAssignment, driver_id)
    if row is None:
        row = DriverAssignment(driver_id=driver_id)
        db.add(row)
    row.daily_trips, row.note = data.daily_trips, data.note or None
    for venue_id in set(before.venue_ids) - wanted:
        await db.delete(await db.get_one(DriverPreferredVenue, (driver_id, venue_id)))
    db.add_all(
        DriverPreferredVenue(driver_id=driver_id, venue_id=v)
        for v in wanted - set(before.venue_ids)
    )
    await log(
        db,
        actor,
        "driver.assigned",
        "driver",
        driver_id,
        {"venues": sorted(map(str, wanted)), "daily_trips": data.daily_trips},
        ip,
    )
    await db.commit()
    return await get_assignment(db, driver_id)


async def delete_assignment(
    db: AsyncSession, *, actor: User, driver_id: uuid.UUID, ip: str
) -> AssignmentOut:
    """Снять закрепление. Заведения остаются в карточке водителя как предпочтение."""
    row = await db.get(DriverAssignment, driver_id)
    if row is not None:
        await db.delete(row)
        await log(db, actor, "driver.unassigned", "driver", driver_id, {}, ip)
        await db.commit()
    return await get_assignment(db, driver_id)


async def set_target(
    db: AsyncSession,
    *,
    actor: User,
    shift_date: date,
    driver_id: uuid.UUID,
    trips: int | None,
    ip: str,
) -> None:
    await ensure_driver(db, driver_id)
    row = await db.get(ShiftDriverTarget, (shift_date, driver_id))
    if trips is None:
        if row is None:
            return
        await db.delete(row)
    elif row is None:
        db.add(ShiftDriverTarget(shift_date=shift_date, driver_id=driver_id, trips=trips))
    else:
        row.trips = trips
    payload = {"shift_date": shift_date.isoformat(), "trips": trips}
    await log(db, actor, "shift.driver_target", "driver", driver_id, payload, ip)
    await db.commit()


async def log(
    db: AsyncSession,
    actor: User | None,
    action: str,
    entity: str,
    entity_id: uuid.UUID,
    payload: Mapping[str, object],
    ip: str | None,
) -> None:
    await record_event(
        db,
        actor=actor,
        action=action,
        entity_type=entity,
        entity_id=str(entity_id),
        payload=dict(payload),
        ip=ip,
    )


# --- Вход алгоритма -----------------------------------------------------------------------


@dataclass
class World:
    data: ShiftInputOut
    drivers: list[Driver]
    targets: dict[uuid.UUID, int]
    expected: dict[Key, int]
    names: dict[str, str]
    fingerprint: str


def shift_start(shift_date: date) -> datetime:
    return rules.at(shift_date, rules.parse_hhmm(get_settings().shift_window_start))


async def latest(db: AsyncSession, shift_date: date, kind: str, *states: str) -> Plan | None:
    stmt = select(Plan).where(Plan.shift_date == shift_date, Plan.kind == kind)
    if states:
        stmt = stmt.where(Plan.status.in_(states))
    return await db.scalar(
        stmt.order_by(Plan.version.desc()).limit(1).execution_options(populate_existing=True)
    )


async def draft_of(db: AsyncSession, shift_date: date) -> PlanDraft | None:
    return await db.scalar(
        select(PlanDraft)
        .where(PlanDraft.shift_date == shift_date)
        .execution_options(populate_existing=True)
    )


async def edits_count(db: AsyncSession, shift_date: date) -> int:
    draft = await draft_of(db, shift_date)
    return len(draft.history) if draft else 0


async def drop_edits(db: AsyncSession, shift_date: date, *, discard: bool) -> None:
    """Новый план вместо правленого: правки терять нельзя, пока админ не согласился."""
    draft = await draft_of(db, shift_date)
    if draft is None:
        return
    if draft.history and not discard:
        raise conflict(
            "edits_exist", "Есть неопубликованные ручные правки — опубликуйте или отмените их"
        )
    await db.delete(draft)
    await db.flush()


async def is_running(db: AsyncSession, shift_date: date) -> bool:
    """Первый рейс опубликованного плана уже начался."""
    plan = await latest(db, shift_date, FINAL, "published")
    if plan is None:
        return False
    first = await db.scalar(select(func.min(PlanTrip.arrive_at)).where(PlanTrip.plan_id == plan.id))
    return first is not None and first <= clock.utcnow()


async def ensure_not_running(db: AsyncSession, shift_date: date) -> None:
    if await is_running(db, shift_date):
        raise conflict(
            "shift_running", "Рейсы уже начались — план можно только править, не строить заново"
        )


async def working(db: AsyncSession, shift_date: date) -> Plan | None:
    """План, с которым работает админ: последний, а когда рейсы уже едут — опубликованный."""
    states = ("published",) if await is_running(db, shift_date) else ()
    return await latest(db, shift_date, FINAL, *states)


async def promised(db: AsyncSession, shift_date: date) -> dict[uuid.UUID, int]:
    plan = await latest(db, shift_date, PRELIMINARY)
    if plan is None:
        return {}
    rows = await db.execute(
        select(PlanDriverCount.driver_id, func.sum(PlanDriverCount.trips))
        .where(PlanDriverCount.plan_id == plan.id)
        .group_by(PlanDriverCount.driver_id)
    )
    return {driver_id: int(n) for driver_id, n in rows}


async def read_world(db: AsyncSession, shift_date: date) -> World:
    data = await company_service.shift_input(db, shift_date)
    fixed = {a.driver_id: a.daily_trips for a in await db.scalars(select(DriverAssignment))}
    targets = {
        t.driver_id: t.trips
        for t in await db.scalars(
            select(ShiftDriverTarget).where(ShiftDriverTarget.shift_date == shift_date)
        )
    }
    promises = await promised(db, shift_date)
    drivers = [
        Driver(
            key=d.driver_id,
            seats=d.seats,
            venues=frozenset(d.preferred_venue_ids) if d.driver_id in fixed else frozenset(),
            fixed_trips=targets.get(d.driver_id, fixed.get(d.driver_id)),
            promised=promises.get(d.driver_id),
        )
        for d in data.drivers
    ]
    expected_rows = await db.execute(
        select(NightRequest.venue_id, NightRequest.expected_people, Venue.name)
        .join(Venue, Venue.id == NightRequest.venue_id)
        .where(
            NightRequest.shift_date == shift_date,
            NightRequest.needed.is_(True),
            Venue.is_active.is_(True),
        )
    )
    expected: dict[Key, int] = {}
    names = {str(d.driver_id): d.full_name for d in data.drivers}
    for venue_id, people, name in expected_rows:
        expected[venue_id] = people or 0
        names[str(venue_id)] = name
    names |= {str(v.venue_id): v.venue_name for v in data.venues}

    digest = hashlib.sha256()
    for v in sorted(data.venues, key=lambda v: str(v.venue_id)):
        digest.update(f"{v.venue_id}{v.pickup}".encode())
        for p in sorted(v.people, key=lambda p: str(p.item_id)):
            digest.update(f"{p.item_id}{p.exit_at.timestamp()}{p.point}".encode())
    for d in drivers:
        rule = sorted(map(str, d.venues))
        digest.update(f"{d.key}{d.seats}{d.fixed_trips}{rule}".encode())
    return World(data, drivers, targets, expected, names, digest.hexdigest())


async def lock(db: AsyncSession, shift_date: date) -> None:
    """Один план смены строится в один момент (лок держится до конца транзакции)."""
    got = await db.scalar(
        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": shift_date.toordinal()}
    )
    if not got:
        raise conflict(
            "plan_building", "План этой смены сейчас строится или меняется — подождите немного"
        )


async def new_plan(
    db: AsyncSession, shift_date: date, kind: str, plan_status: str, fingerprint: str
) -> Plan:
    last = await latest(db, shift_date, kind)
    plan = Plan(
        id=uuid.uuid4(),
        shift_date=shift_date,
        kind=kind,
        status=plan_status,
        version=last.version + 1 if last else 1,
        fingerprint=fingerprint,
        built_at=clock.utcnow(),
    )
    db.add(plan)
    await db.flush()
    return plan


def readable(warnings: Iterable[str], names: dict[str, str]) -> list[str]:
    out = []
    for w in warnings:
        for key, name in names.items():
            w = w.replace(key, name)
        out.append(w)
    return out


async def _incomplete(db: AsyncSession, shift_date: date) -> list[str]:
    return [
        f"{d.full_name}: нет дома или машины — в план не попал"
        for d in await company_service.drivers(db, shift_date)
        if not d.absent and not d.complete
    ]


async def venue_point(db: AsyncSession, venue_id: uuid.UUID) -> Point:
    v = await db.get_one(Venue, venue_id)
    return Point(lat=v.pickup_lat, lon=v.pickup_lon)


# --- Построение ---------------------------------------------------------------------------


async def build_preliminary(
    db: AsyncSession,
    routing: RoutingProvider,
    *,
    actor: User | None,
    shift_date: date,
    ip: str | None = None,
) -> Plan:
    await lock(db, shift_date)
    if await latest(db, shift_date, FINAL, "published"):
        raise conflict("already_published", "Окончательный план уже опубликован")
    world = await read_world(db, shift_date)
    travel = Travel()
    points: dict[Key, Point] = {d.driver_id: d.home for d in world.data.drivers}
    for v in await db.scalars(select(Venue).where(Venue.id.in_(list(world.expected)))):
        points[v.id] = Point(lat=v.pickup_lat, lon=v.pickup_lon)
    await load(routing, travel, points, [d.key for d in world.drivers], list(world.expected))
    result = preliminary(world.expected, world.drivers, travel)
    plan = await new_plan(db, shift_date, PRELIMINARY, "published", world.fingerprint)
    plan.published_at = plan.built_at
    plan.warnings = [
        *readable(result.warnings, world.names),
        *await _incomplete(db, shift_date),
    ]
    for driver, venues in result.venues.items():
        db.add_all(
            PlanDriverCount(plan_id=plan.id, driver_id=driver, venue_id=v, trips=n)
            for v, n in venues.items()
        )
    payload: dict[str, object] = {"shift_date": shift_date.isoformat(), "version": plan.version}
    await log(db, actor, "plan.preliminary_built", "plan", plan.id, payload, ip)
    await db.commit()
    return plan


async def build_final_plan(
    db: AsyncSession,
    routing: RoutingProvider,
    *,
    actor: User | None,
    shift_date: date,
    ip: str | None = None,
    discard_edits: bool = False,
) -> Plan:
    await lock(db, shift_date)
    await ensure_not_running(db, shift_date)
    await drop_edits(db, shift_date, discard=discard_edits)
    world = await read_world(db, shift_date)
    start = shift_start(shift_date)
    points: dict[Key, Point] = {d.driver_id: d.home for d in world.data.drivers}
    people = []
    item_names = {}
    for v in world.data.venues:
        points[v.venue_id] = v.pickup
        for p in v.people:
            points[p.item_id] = p.point
            item_names[str(p.item_id)] = f"{p.full_name} ({v.venue_name})"
            exit_s = int((p.exit_at - start).total_seconds())
            people.append(Person(p.item_id, v.venue_id, exit_s))
    built = await build_final(
        routing,
        points,
        people,
        world.drivers,
        time_limit_s=get_settings().dispatch_solver_seconds,
    )
    plan = await new_plan(db, shift_date, FINAL, "draft", world.fingerprint)
    plan.warnings = [
        *readable(built.assignment.warnings, world.names),
        *_hour_warnings(built, world.names),
        *(
            f"{item_names[str(k)]}: до адреса нет дороги — поправьте точку на карте"
            for k in built.grouping.unreachable
        ),
        *await _incomplete(db, shift_date),
    ]
    await _save_trips(db, plan, built, start, world.names, world.data)
    payload: dict[str, object] = {
        "shift_date": shift_date.isoformat(),
        "version": plan.version,
        "trips": len(built.grouping.trips),
        "uncovered": len(built.assignment.uncovered),
    }
    await log(db, actor, "plan.final_built", "plan", plan.id, payload, ip)
    await db.commit()
    return plan


def _hour_warnings(built: FinalPlan, names: dict[str, str]) -> list[str]:
    """Что не укладывается в «час на рейс» или идёт впритык — админ решает сам."""
    r = Rules()
    out = [
        f"Рейс {t.key}: {cycle(t, built.travel) // 60} мин вместе с дорогой до следующей точки — "
        "дольше часа, адрес далеко"
        for t in built.grouping.trips
        if cycle(t, built.travel) > r.cycle_s
    ]
    for route in built.assignment.routes.values():
        for a, b in pairwise(route):
            if (lack := shortage(a, b, built.travel, r)) > 0:
                spare = (r.buffer_s - lack) // 60
                out.append(f"Впритык: {a.key} → {b.key}, запас {spare} мин")
    return readable(out, names)


async def _save_trips(
    db: AsyncSession,
    plan: Plan,
    built: FinalPlan,
    start: datetime,
    names: dict[str, str],
    data: ShiftInputOut,
) -> None:
    people = {p.item_id: p for v in data.venues for p in v.people}
    routes: list[tuple[Any, list[Trip]]] = [
        *built.assignment.routes.items(),
        (None, built.assignment.uncovered),
    ]
    for driver_id, trips in routes:
        for seq, t in enumerate(trips, start=1):
            row = PlanTrip(
                id=uuid.uuid4(),
                plan_id=plan.id,
                venue_id=t.venue,
                driver_id=driver_id,
                seq=seq,
                label=readable([t.key], names)[0],
                arrive_at=start + timedelta(seconds=t.arrive_s),
                ready_at=start + timedelta(seconds=t.ready_s),
                end_at=start + timedelta(seconds=t.end_s),
                distance_m=t.distance_m,
            )
            db.add(row)
            await db.flush()
            db.add_all(
                PlanTripStop(
                    trip_id=row.id,
                    seq=i,
                    item_id=item,
                    eta=start + timedelta(seconds=eta),
                    exit_at=people[item].exit_at,
                    lat=people[item].point.lat,
                    lon=people[item].point.lon,
                )
                for i, (item, eta) in enumerate(zip(t.people, t.drop_s, strict=True), start=1)
            )


async def publish(
    db: AsyncSession, *, actor: User, plan_id: uuid.UUID, force: bool, ip: str
) -> PlanOut:
    plan = await db.get(Plan, plan_id, populate_existing=True)
    if plan is None or plan.kind != FINAL:
        raise plan_not_found()
    await lock(db, plan.shift_date)
    newest = await latest(db, plan.shift_date, FINAL)
    if newest is None or newest.id != plan.id:
        raise conflict("plan_replaced", "Есть более новый план — откройте его")
    if plan.status == "draft":
        await ensure_not_running(db, plan.shift_date)
        await drop_edits(db, plan.shift_date, discard=False)
        world = await read_world(db, plan.shift_date)
        if world.fingerprint != plan.fingerprint and not force:
            raise conflict(
                "plan_outdated",
                "Заявки или водители изменились после построения — постройте план заново",
            )
        plan.status, plan.published_at, plan.published_by = "published", clock.utcnow(), actor.id
        payload: dict[str, object] = {"version": plan.version, "force": force}
        await log(db, actor, "plan.published", "plan", plan.id, payload, ip)
        await db.commit()
    return await view(db, plan)


# --- Просмотр -----------------------------------------------------------------------------


async def trips_out(
    db: AsyncSession, plan_id: uuid.UUID, driver_id: uuid.UUID | None = None
) -> list[TripOut]:
    stmt = (
        select(PlanTrip, Venue)
        .join(Venue, Venue.id == PlanTrip.venue_id)
        .where(PlanTrip.plan_id == plan_id)
        .order_by(PlanTrip.arrive_at, PlanTrip.label)
    )
    if driver_id is not None:
        stmt = stmt.where(PlanTrip.driver_id == driver_id)
    rows = list(await db.execute(stmt))
    stops: dict[uuid.UUID, list[StopOut]] = {}
    for stop, item, e in await db.execute(
        select(PlanTripStop, NightRequestItem, Employee)
        .join(NightRequestItem, NightRequestItem.id == PlanTripStop.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(PlanTripStop.trip_id.in_([t.id for t, _ in rows]))
        .order_by(PlanTripStop.seq)
    ):
        lat, lon, note = e.home_lat, e.home_lon, e.home_note
        if item.override_lat is not None and item.override_lon is not None:
            lat, lon, note = item.override_lat, item.override_lon, item.override_note
        stops.setdefault(stop.trip_id, []).append(
            StopOut(
                item_id=item.id,
                full_name=e.full_name,
                phone=e.phone if driver_id is None else None,
                point=Point(lat=lat, lon=lon),
                note=note,
                eta=stop.eta,
            )
        )
    return [
        TripOut(
            id=t.id,
            label=t.label,
            venue_id=v.id,
            venue_name=v.name,
            pickup=Point(lat=v.pickup_lat, lon=v.pickup_lon),
            pickup_note=v.pickup_note,
            driver_id=t.driver_id,
            arrive_at=t.arrive_at,
            ready_at=t.ready_at,
            end_at=t.end_at,
            distance_m=t.distance_m,
            stops=stops.get(t.id, []),
        )
        for t, v in rows
    ]


async def view(db: AsyncSession, plan: Plan) -> PlanOut:
    world = await read_world(db, plan.shift_date)
    promises = await promised(db, plan.shift_date)
    trips = await trips_out(db, plan.id)
    counts: dict[uuid.UUID, list[VenueTrips]] = {}
    for c, name in await db.execute(
        select(PlanDriverCount, Venue.name)
        .join(Venue, Venue.id == PlanDriverCount.venue_id)
        .where(PlanDriverCount.plan_id == plan.id)
        .order_by(Venue.name)
    ):
        counts.setdefault(c.driver_id, []).append(
            VenueTrips(venue_id=c.venue_id, venue_name=name, trips=c.trips)
        )
    per_driver = Counter(t.driver_id for t in trips)
    ids = {d.driver_id for d in world.data.drivers} | set(counts) | {i for i in per_driver if i}
    users = await db.scalars(select(User).where(User.id.in_(ids)).order_by(User.full_name))
    return PlanOut(
        id=plan.id,
        shift_date=plan.shift_date,
        kind=plan.kind,
        status=plan.status,
        version=plan.version,
        built_at=plan.built_at,
        published_at=plan.published_at,
        outdated=plan.kind == FINAL and world.fingerprint != plan.fingerprint,
        warnings=plan.warnings,
        can_rebuild=not await is_running(db, plan.shift_date),
        edits=await edits_count(db, plan.shift_date),
        drivers=[
            PlanDriverOut(
                driver_id=u.id,
                full_name=u.full_name,
                phone=u.phone,
                promised=promises.get(u.id),
                target=world.targets.get(u.id),
                trips_count=per_driver[u.id] + sum(v.trips for v in counts.get(u.id, [])),
                venues=counts.get(u.id, []),
                trips=[t for t in trips if t.driver_id == u.id],
            )
            for u in users
        ],
        uncovered=[t for t in trips if t.driver_id is None],
    )


async def current(db: AsyncSession, shift_date: date) -> PlanOut:
    """Последний окончательный план (в том числе черновик), а пока его нет — предварительный."""
    plan = await working(db, shift_date) or await latest(db, shift_date, PRELIMINARY)
    if plan is None:
        raise plan_not_found()
    return await view(db, plan)


async def my_shift(db: AsyncSession, *, driver: User, shift_date: date) -> MyShiftOut:
    plan = await latest(db, shift_date, FINAL, "published")
    if plan is None:
        count = (await promised(db, shift_date)).get(driver.id)
        return MyShiftOut(
            shift_date=shift_date, trips_count=count, published=False, version=None, trips=[]
        )
    trips = await trips_out(db, plan.id, driver.id)
    return MyShiftOut(
        shift_date=shift_date,
        trips_count=len(trips),
        published=True,
        version=plan.version,
        trips=trips,
    )
