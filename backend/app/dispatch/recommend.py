"""Рекомендации после публикации: что изменилось в заявках и как лучше поправить план."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError
from app.dispatch import service
from app.dispatch.builder import load
from app.dispatch.engine.model import Key, Person, Rules, Travel, Trip
from app.dispatch.engine.repair import Option, Repair
from app.dispatch.models import Plan, PlanTrip, PlanTripStop, Recommendation
from app.dispatch.schemas import PlanOut, RecommendationOut
from app.geo.schemas import Point
from app.identity.models import User
from app.routing.provider import RoutingProvider
from app.trips import runs
from app.trips.state import steps_of
from app.trips.sync import sync

FRESH = timedelta(seconds=60)


@dataclass
class Saved:
    """Опубликованный план из БД в терминах алгоритма."""

    trips: dict[str, PlanTrip]
    engine: dict[str, Trip]
    stops: dict[uuid.UUID, PlanTripStop]  # по человеку


async def _saved(db: AsyncSession, plan: Plan, start: datetime) -> Saved:
    rows = list(await db.scalars(select(PlanTrip).where(PlanTrip.plan_id == plan.id)))
    stops: dict[uuid.UUID, list[PlanTripStop]] = {}
    for s in await db.scalars(
        select(PlanTripStop)
        .where(PlanTripStop.trip_id.in_([t.id for t in rows]))
        .order_by(PlanTripStop.seq)
    ):
        stops.setdefault(s.trip_id, []).append(s)

    def sec(moment: datetime) -> int:
        return int((moment - start).total_seconds())

    engine = {
        str(t.id): Trip(
            key=str(t.id),
            venue=t.venue_id,
            people=tuple(s.item_id for s in stops[t.id]),
            ready_s=sec(t.ready_at),
            arrive_s=sec(t.arrive_at),
            drop_s=tuple(sec(s.eta) for s in stops[t.id]),
            distance_m=t.distance_m,
        )
        for t in rows
    }
    by_item = {s.item_id: s for group in stops.values() for s in group}
    return Saved({str(t.id): t for t in rows}, engine, by_item)


async def _begun(db: AsyncSession, saved: Saved) -> set[str]:
    steps = await steps_of(db, [row.run_id for row in saved.trips.values()])
    return {key for key, row in saved.trips.items() if row.run_id in steps}


async def _published(db: AsyncSession, shift_date: date) -> Plan:
    plan = await service.latest(db, shift_date, service.FINAL, "published")
    if plan is None:
        raise service.plan_not_found()
    return plan


async def _fresh(
    db: AsyncSession, plan: Plan, fingerprint: str, now: datetime
) -> list[Recommendation]:
    return list(
        await db.scalars(
            select(Recommendation)
            .where(
                Recommendation.plan_id == plan.id,
                Recommendation.fingerprint == fingerprint,
                Recommendation.built_at > now - FRESH,
            )
            .order_by(Recommendation.seq)
        )
    )


async def list_for(
    db: AsyncSession, routing: RoutingProvider, shift_date: date
) -> list[RecommendationOut]:
    plan = await _published(db, shift_date)
    world = await service.read_world(db, shift_date)
    if world.fingerprint == plan.fingerprint:
        return []
    now = clock.utcnow()
    existing = await _fresh(db, plan, world.fingerprint, now)
    if not existing:
        # Свой лок: поиск вариантов не мешает построить план заново. Второй запрос ждёт первого.
        await db.execute(text("SELECT pg_advisory_xact_lock(2, :k)"), {"k": shift_date.toordinal()})
        existing = await _fresh(db, plan, world.fingerprint, now)
    if not existing:
        await db.execute(delete(Recommendation).where(Recommendation.plan_id == plan.id))
        existing = await _build(db, routing, plan, world, now)
        await db.commit()
    return [
        RecommendationOut(
            id=r.id,
            title=r.title,
            effects=r.effects,
            uncovered=sum(t["driver_id"] is None for t in r.trips),
        )
        for r in existing
    ]


async def _build(
    db: AsyncSession,
    routing: RoutingProvider,
    plan: Plan,
    world: service.World,
    now: datetime,
) -> list[Recommendation]:
    start = service.shift_start(plan.shift_date)
    saved = await _saved(db, plan, start)
    begun = await _begun(db, saved)
    now_s = int((now - start).total_seconds())

    people: dict[Key, Person] = {}
    points: dict[Key, Point] = {}
    names = dict(world.names)
    touched: set[Key] = set()
    venues_touched: set[Key] = set()
    for v in world.data.venues:
        points[v.venue_id] = v.pickup
        for p in v.people:
            people[p.item_id] = Person(
                p.item_id, v.venue_id, int((p.exit_at - start).total_seconds())
            )
            points[p.item_id] = p.point
            names[str(p.item_id)] = p.full_name
            old = saved.stops.get(p.item_id)
            same = old and (old.exit_at, old.lat, old.lon) == (p.exit_at, p.point.lat, p.point.lon)
            if not same:
                touched.add(p.item_id)
                venues_touched.add(v.venue_id)
    for key, row in saved.trips.items():
        names[key] = row.label
        if any(k not in people for k in saved.engine[key].people):
            venues_touched.add(row.venue_id)
        # Заведение могло снять заявку целиком — точка забора нужна для дороги водителя дальше.
        if row.venue_id not in points:
            points[row.venue_id] = await service.venue_point(db, row.venue_id)
    for key, t in saved.engine.items():
        if key in begun or saved.trips[key].arrive_at <= now:
            touched -= set(t.people)  # начавшийся рейс едет по старым данным
            for k in t.people:
                if k in people:
                    moment = saved.stops[k].exit_at
                    people[k] = Person(k, t.venue, int((moment - start).total_seconds()))

    routes: dict[Key, list[Trip]] = {d.key: [] for d in world.drivers}
    uncovered: list[Trip] = []
    released: dict[Key, Key] = {}
    for key, row in sorted(saved.trips.items(), key=lambda kv: kv[1].seq):
        moved = saved.engine[key]
        if row.driver_id is None:
            uncovered.append(moved)
            continue
        routes.setdefault(row.driver_id, []).append(moved)
        if row.arrive_at <= now < row.end_at and not any(k in people for k in moved.people):
            released[row.driver_id] = row.venue_id
    absent = [k for k in routes if k not in {d.key for d in world.drivers}]
    for k in absent:
        user = await db.get(User, k)
        names[str(k)] = user.full_name if user else ""

    travel = Travel()
    travel.venues = [k for k in points if k not in people]
    targets: list[Key] = [k for k in points if k not in people]
    lasts: set[Key] = {t.last for t in saved.engine.values()}
    for k in lasts - set(points):
        s = saved.stops[k]
        points[k] = Point(lat=s.lat, lon=s.lon)
    sources = lasts | {k for k, p in people.items() if p.venue in venues_touched}
    await load(routing, travel, points, [*sources, *released.values()], targets)
    for venue in venues_touched:
        homes = [k for k, p in people.items() if p.venue == venue]
        await load(routing, travel, points, [venue, *homes], homes)

    repair = Repair(
        routes=routes,
        uncovered=uncovered,
        people=people,
        drivers={d.key: d for d in world.drivers},
        now_s=now_s,
        travel=travel,
        rules=Rules(),
        released=released,
        touched=touched,
        begun=begun,
        pinned={k for k, row in saved.trips.items() if row.manual},
        fixed_time={k for k, row in saved.trips.items() if row.fixed_arrive},
    )
    out = []
    options = repair.options()
    for seq, option in enumerate(options, start=1):
        keeps = len(options) > 1 and seq == 1
        notes = service.readable(option.notes, names)
        rec = Recommendation(
            id=uuid.uuid4(),
            plan_id=plan.id,
            fingerprint=world.fingerprint,
            seq=seq,
            title="Водители не теряют рейсы" if keeps else "Минимум изменений",
            effects=notes or ["Рейсы и водители те же"],
            trips=_serialize(option, saved, people, points, start, names, now, begun),
            built_at=now,
        )
        db.add(rec)
        out.append(rec)
    await db.flush()
    return out


def _serialize(
    option: Option,
    saved: Saved,
    people: dict[Key, Person],
    points: dict[Key, Point],
    start: datetime,
    names: dict[str, str],
    now: datetime,
    begun: set[str],
) -> list[dict[str, Any]]:
    def iso(seconds: int) -> str:
        return (start + timedelta(seconds=seconds)).isoformat()

    out = []
    for driver, trips in [*option.routes.items(), (None, option.uncovered)]:
        for seq, t in enumerate(trips, start=1):
            row = saved.trips.get(t.key)
            started = row is not None and (t.key in begun or row.arrive_at <= now)
            stops = []
            for k, eta in zip(t.people, t.drop_s, strict=True):
                old = saved.stops.get(k)
                point = points[k]
                if started and row is not None and old is not None and old.trip_id == row.id:
                    point = Point(lat=old.lat, lon=old.lon)  # едет по прежним данным
                stops.append(
                    {
                        "item_id": str(k),
                        "eta": iso(eta),
                        "exit_at": iso(people[k].exit_s),
                        "lat": point.lat,
                        "lon": point.lon,
                    }
                )
            out.append(
                {
                    "driver_id": str(driver) if driver else None,
                    "venue_id": str(t.venue),
                    "seq": seq,
                    "label": row.label if row else service.readable([t.key], names)[0],
                    "arrive_at": iso(t.arrive_s),
                    "ready_at": iso(t.ready_s),
                    "end_at": iso(t.end_s),
                    "distance_m": t.distance_m,
                    "from_trip": t.key if row else None,
                    "begun": t.key in begun,
                    "run_id": str(row.run_id if row else uuid.uuid4()),
                    "manual": row.manual if row else False,
                    "fixed_arrive": row.fixed_arrive if row else False,
                    "stops": stops,
                }
            )
    return out


async def apply(db: AsyncSession, *, actor: User, recommendation_id: uuid.UUID, ip: str) -> PlanOut:
    expired = service.conflict(
        "recommendation_expired", "Данные уже изменились — обновите рекомендации"
    )
    rec = await db.get(Recommendation, recommendation_id, populate_existing=True)
    if rec is None:
        raise expired
    old = await db.get_one(Plan, rec.plan_id)
    await service.lock(db, old.shift_date)
    newest = await _published(db, old.shift_date)
    world = await service.read_world(db, old.shift_date)
    if newest.id != old.id or world.fingerprint != rec.fingerprint:
        raise expired
    await service.drop_edits(db, old.shift_date, discard=False)
    now = clock.utcnow()
    before = {
        str(t.id): t for t in await db.scalars(select(PlanTrip).where(PlanTrip.plan_id == old.id))
    }
    steps = await steps_of(db, [t.run_id for t in before.values()])
    for t in rec.trips:
        source = before.get(t["from_trip"] or "")
        begun_before_advice = source is not None and (
            source.arrive_at <= rec.built_at or t.get("begun", False)
        )
        unchanged = (
            source is not None
            and str(source.driver_id) == str(t["driver_id"])
            and source.arrive_at == datetime.fromisoformat(t["arrive_at"])
        )
        # Пока админ думал, рейс начался: менять его уже нельзя.
        if not begun_before_advice and not unchanged:
            moments = [datetime.fromisoformat(t["arrive_at"])]
            moments += [source.arrive_at] if source else []
            pressed = source is not None and source.run_id in steps
            if (pressed or min(moments) <= now) and t["driver_id"] is not None:
                raise expired

    plan = await service.new_plan(db, old.shift_date, service.FINAL, "published", rec.fingerprint)
    plan.published_at, plan.published_by = now, actor.id
    plan.warnings = [
        f"Рейс {t['label']} остался без водителя" for t in rec.trips if t["driver_id"] is None
    ]
    for t in rec.trips:
        row = PlanTrip(
            id=uuid.uuid4(),
            plan_id=plan.id,
            venue_id=uuid.UUID(t["venue_id"]),
            driver_id=uuid.UUID(t["driver_id"]) if t["driver_id"] else None,
            seq=t["seq"],
            label=t["label"],
            arrive_at=datetime.fromisoformat(t["arrive_at"]),
            ready_at=datetime.fromisoformat(t["ready_at"]),
            end_at=datetime.fromisoformat(t["end_at"]),
            distance_m=t["distance_m"],
            run_id=uuid.UUID(t["run_id"]),
            manual=t.get("manual", False),
            fixed_arrive=t.get("fixed_arrive", False),
        )
        db.add(row)
        await db.flush()
        db.add_all(
            PlanTripStop(
                trip_id=row.id,
                seq=i,
                item_id=uuid.UUID(s["item_id"]),
                eta=datetime.fromisoformat(s["eta"]),
                exit_at=datetime.fromisoformat(s["exit_at"]),
                lat=s["lat"],
                lon=s["lon"],
            )
            for i, s in enumerate(t["stops"], start=1)
        )
    await service.log(
        db,
        actor,
        "plan.recommendation_applied",
        "plan",
        plan.id,
        {"version": plan.version, "title": rec.title, "effects": rec.effects},
        ip,
    )
    await db.execute(delete(Recommendation).where(Recommendation.plan_id == old.id))
    await sync(db, plan)
    await db.commit()
    from app.notify.events import plan_published  # notify зависит от dispatch

    await plan_published(db, plan)
    return await service.view(db, plan)


async def nobody_came(db: AsyncSession, *, actor: User, trip_id: uuid.UUID, ip: str) -> date:
    """«Никто не вышел»: люди рейса снимаются с заявки, водитель свободен у заведения."""
    trip = await db.get(PlanTrip, trip_id)
    if trip is None:
        raise DomainError("trip_not_found", "Рейс не найден", status_code=404)
    plan = await db.get_one(Plan, trip.plan_id)
    if (await _published(db, plan.shift_date)).id != plan.id:
        raise service.conflict("plan_replaced", "Есть более новый план — откройте его")
    run = await runs.ensure(db, trip, plan.shift_date)
    count = await runs.cancel(db, run, trip_id=trip.id, actor=actor)
    run.by_admin = True
    await service.log(
        db, actor, "plan.nobody_came", "plan_trip", trip.id, {"label": trip.label, "n": count}, ip
    )
    await db.commit()
    return plan.shift_date
