"""Черновик ручных правок: хранение, действия, отмена, публикация.

Опубликованный план не меняется, пока админ не опубликует черновик. Правки идут по номеру
(revision): кто правит по старому номеру, получает «План изменился».
"""

import uuid
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError
from app.directory.models import Employee, Venue
from app.dispatch import service
from app.dispatch.builder import load
from app.dispatch.engine import edit
from app.dispatch.engine.edit import Action, Board, EditError, ETrip, Stop, Trips, Warn
from app.dispatch.engine.model import Key, Travel
from app.dispatch.models import Plan, PlanDraft, PlanTrip, PlanTripStop, Recommendation
from app.dispatch.schemas import (
    CandidateOut,
    ChangeIn,
    DraftDriverOut,
    DraftOut,
    DraftPersonOut,
    DraftStopOut,
    DraftTripOut,
    DraftVenueOut,
    DraftWarningOut,
    PlanOut,
)
from app.geo.schemas import Point
from app.identity.models import User
from app.routing.provider import RoutingProvider
from app.shifts import company_service
from app.shifts.models import NightRequestItem
from app.trips.state import steps_of
from app.trips.sync import sync


def not_found() -> DomainError:
    return DomainError("draft_not_found", "Черновика правок нет", status_code=404)


def changed() -> DomainError:
    return service.conflict(
        "draft_changed", "План изменил другой админ — посмотрите новый вариант и повторите"
    )


def dump(trips: Trips) -> dict[str, Any]:
    return {k: asdict(t) for k, t in trips.items()}


def parse_trip(raw: dict[str, Any]) -> ETrip:
    stops = tuple(Stop(**s) for s in raw["stops"])
    run = raw.get("run") or raw["key"]
    return ETrip(**{**raw, "run": run, "stops": stops, "drop_s": tuple(raw["drop_s"])})


@dataclass
class Context:
    draft: PlanDraft
    base: Trips
    board: Board
    roads: Roads
    world: service.World
    everyone: dict[str, tuple[str, Stop]]  # заявка сейчас: человек → (заведение, данные)

    def seat(self, trips: Trips) -> None:
        """Новые рейсы на доске; кто никуда не посажен — «Без рейса»."""
        seen = {s.item for t in trips.values() for s in t.stops}
        self.board.trips = trips
        self.board.loose = {k: v for k, v in self.everyone.items() if k not in seen}


class Roads:
    """Дороги — только нужные пары (остальное отвечает кэш матриц)."""

    def __init__(self, routing: RoutingProvider, travel: Travel, points: dict[Key, Point]) -> None:
        self.routing = routing
        self.travel = travel
        self.points = points

    async def inside(self, venue: str, stops: list[Stop]) -> None:
        for s in stops:
            self.points[s.item] = Point(lat=s.lat, lon=s.lon)
        items: list[Key] = [s.item for s in stops]
        await load(self.routing, self.travel, self.points, [venue, *items], items)

    async def onward(self, trips: Trips) -> None:
        """От последней высадки каждого рейса до всех заведений."""
        lasts: dict[Key, Point] = {
            t.last: Point(lat=t.stops[-1].lat, lon=t.stops[-1].lon) for t in trips.values()
        }
        points = self.points | lasts
        await load(self.routing, self.travel, points, list(lasts), list(self.travel.venues))


async def base_trips(db: AsyncSession, plan: Plan) -> Trips:
    start = service.shift_start(plan.shift_date)
    rows = list(await db.scalars(select(PlanTrip).where(PlanTrip.plan_id == plan.id)))
    stops: dict[uuid.UUID, list[tuple[PlanTripStop, str]]] = {}
    for stop, name in await db.execute(
        select(PlanTripStop, Employee.full_name)
        .join(NightRequestItem, NightRequestItem.id == PlanTripStop.item_id)
        .join(Employee, Employee.id == NightRequestItem.employee_id)
        .where(PlanTripStop.trip_id.in_([r.id for r in rows]))
        .order_by(PlanTripStop.seq)
    ):
        stops.setdefault(stop.trip_id, []).append((stop, name))

    def sec(moment: Any) -> int:
        return int((moment - start).total_seconds())

    return {
        str(r.id): ETrip(
            key=str(r.id),
            venue=str(r.venue_id),
            label=r.label,
            driver=str(r.driver_id) if r.driver_id else None,
            stops=tuple(
                Stop(str(s.item_id), name, sec(s.exit_at), s.lat, s.lon) for s, name in stops[r.id]
            ),
            ready_s=sec(r.ready_at),
            arrive_s=sec(r.arrive_at),
            drop_s=tuple(sec(s.eta) for s, _ in stops[r.id]),
            distance_m=r.distance_m,
            manual=r.manual,
            fixed_arrive=r.fixed_arrive,
            run=str(r.run_id),
        )
        for r in rows
    }


async def context(db: AsyncSession, routing: RoutingProvider, draft: PlanDraft) -> Context:
    day = draft.shift_date
    plan = await service.working(db, day)
    if plan is None or plan.id != draft.base_plan_id:
        raise service.conflict(
            "draft_stale", "Появился новый план смены — отмените правки и начните с него"
        )
    start = service.shift_start(day)
    world = await service.read_world(db, day)
    base = await base_trips(db, plan)
    stored = {k: parse_trip(raw) for k, raw in draft.trips.items()}

    names = dict(world.names)
    everyone: dict[str, tuple[str, Stop]] = {}
    for v in world.data.venues:
        for p in v.people:
            exit_s = int((p.exit_at - start).total_seconds())
            stop = Stop(str(p.item_id), p.full_name, exit_s, p.point.lat, p.point.lon)
            everyone[stop.item] = (str(v.venue_id), stop)
    venue_ids = {t.venue for t in [*base.values(), *stored.values()]}
    venue_ids |= {str(v.venue_id) for v in world.data.venues}
    points: dict[Key, Point] = {str(d.driver_id): d.home for d in world.data.drivers}
    for venue in await db.scalars(
        select(Venue).where(Venue.id.in_([uuid.UUID(v) for v in venue_ids]))
    ):
        points[str(venue.id)] = Point(lat=venue.pickup_lat, lon=venue.pickup_lon)
        names[str(venue.id)] = venue.name
    for d in await company_service.drivers(db, day):
        names[str(d.driver_id)] = d.full_name
    ids = {t.driver for t in [*base.values(), *stored.values()] if t.driver} - set(names)
    for u in await db.scalars(select(User).where(User.id.in_([uuid.UUID(i) for i in ids]))):
        names[str(u.id)] = u.full_name

    travel = Travel()
    travel.venues = sorted(venue_ids)
    drivers = {
        str(d.key): replace(d, key=str(d.key), venues=frozenset(str(v) for v in d.venues))
        for d in world.drivers
    }
    now_s = int((clock.utcnow() - start).total_seconds())
    board = Board(stored, {}, drivers, names, now_s, travel)
    runs = {uuid.UUID(t.run) for t in [*base.values(), *stored.values()]}
    board.steps = {str(k): v for k, v in (await steps_of(db, runs)).items()}
    roads = Roads(routing, travel, points)
    for t in stored.values():  # у кого поменялись время, адрес или состав
        fresh = [everyone[s.item][1] for s in t.stops if s.item in everyone]
        if not board.started(t) and fresh != list(t.stops):
            await roads.inside(t.venue, fresh)
    ctx = Context(draft, base, board, roads, world, everyone)
    ctx.seat(edit.refresh(board, base, everyone))
    return ctx


# --- Просмотр ---------------------------------------------------------------------------------


async def fresh_warnings(ctx: Context) -> tuple[list[Warn], list[Warn]]:
    """(появились из-за правок — их надо подтвердить, были и до них)."""
    b = ctx.board
    await ctx.roads.onward(ctx.base | b.trips)
    seen = {s.item for t in ctx.base.values() for s in t.stops}
    loose = {k: v for k, v in ctx.everyone.items() if k not in seen}
    old = {w.text for w in edit.warnings(replace(b, trips=ctx.base, loose=loose))}
    now = edit.warnings(b)
    new = edit.started_changes(ctx.base, b.trips, b)
    return (
        [*new, *(w for w in now if w.text not in old)],
        [w for w in now if w.text in old],
    )


async def view(db: AsyncSession, ctx: Context) -> DraftOut:
    b, draft = ctx.board, ctx.draft
    new, old = await fresh_warnings(ctx)
    base = await db.get_one(Plan, draft.base_plan_id)
    editor = await db.get_one(User, draft.updated_by)
    start = service.shift_start(draft.shift_date)
    routes = edit.by_driver(b.trips)
    edited = set(edit.touched(ctx.base, b.trips))

    def at(seconds: int) -> Any:
        return start + timedelta(seconds=seconds)

    def person(stop: Stop) -> dict[str, Any]:
        return {"item_id": stop.item, "full_name": stop.name, "exit_at": at(stop.exit_s)}

    trips = [
        DraftTripOut(
            id=t.key,
            label=t.label,
            venue_id=uuid.UUID(t.venue),
            venue_name=b.names.get(t.venue, ""),
            driver_id=uuid.UUID(t.driver) if t.driver else None,
            arrive_at=at(t.arrive_s),
            ready_at=at(t.ready_s),
            end_at=at(t.end_s),
            distance_m=t.distance_m,
            state="finished" if b.finished(t) else "started" if b.started(t) else "planned",
            edited=t.key in edited,
            stops=[
                DraftStopOut(**person(s), eta=at(eta))
                for s, eta in zip(t.stops, t.drop_s, strict=True)
            ],
        )
        for t in sorted(b.trips.values(), key=lambda t: (t.arrive_s, t.label))
    ]
    return DraftOut(
        id=draft.id,
        shift_date=draft.shift_date,
        revision=draft.revision,
        base_version=base.version,
        base_published=base.status == "published",
        updated_by=editor.full_name,
        updated_at=draft.updated_at,
        undo=draft.history[-1]["title"] if draft.history else None,
        trips=trips,
        drivers=sorted(
            (
                DraftDriverOut(
                    driver_id=uuid.UUID(k),
                    full_name=b.names.get(k, ""),
                    seats=b.drivers[k].seats if k in b.drivers else None,
                    working=k in b.drivers,
                    trips_count=len(routes.get(k, [])),
                )
                for k in {*b.drivers, *routes}
            ),
            key=lambda d: d.full_name,
        ),
        venues=sorted(
            (
                DraftVenueOut(venue_id=uuid.UUID(v), name=b.names.get(v, ""))
                for v in {venue for venue, _ in ctx.everyone.values()}
            ),
            key=lambda v: v.name,
        ),
        loose=[
            DraftPersonOut(**person(s), venue_id=uuid.UUID(v))
            for v, s in sorted(b.loose.values(), key=lambda p: (p[1].exit_s, p[1].name))
        ],
        changes=edit.changes(ctx.base, b.trips, b.names),
        warnings=[
            *(DraftWarningOut(text=w.text, trip_ids=list(w.trips), new=True) for w in new),
            *(DraftWarningOut(text=w.text, trip_ids=list(w.trips), new=False) for w in old),
        ],
    )


async def get(db: AsyncSession, routing: RoutingProvider, day: date) -> DraftOut:
    draft = await service.draft_of(db, day)
    if draft is None:
        raise not_found()
    return await view(db, await context(db, routing, draft))


# --- Правки -----------------------------------------------------------------------------------


async def open_draft(
    db: AsyncSession, routing: RoutingProvider, *, actor: User, day: date
) -> DraftOut:
    """Начать правку или продолжить начатую (в том числе другим админом)."""
    await service.lock(db, day)
    draft = await service.draft_of(db, day)
    plan = await service.working(db, day)
    if plan is None:
        raise service.plan_not_found()
    if draft is not None and not draft.history and draft.base_plan_id != plan.id:
        await db.delete(draft)  # пустой черновик от прежнего плана — терять нечего
        await db.flush()
        draft = None
    if draft is None:
        draft = PlanDraft(
            id=uuid.uuid4(),
            shift_date=day,
            base_plan_id=plan.id,
            revision=1,
            trips=dump(await base_trips(db, plan)),
            history=[],
            updated_by=actor.id,
            updated_at=clock.utcnow(),
        )
        db.add(draft)
        await db.commit()
    return await view(db, await context(db, routing, draft))


async def _take(db: AsyncSession, draft_id: uuid.UUID, revision: int | None) -> PlanDraft:
    draft = await db.get(PlanDraft, draft_id, populate_existing=True)
    if draft is None:
        raise not_found()
    await service.lock(db, draft.shift_date)
    draft = await db.get(PlanDraft, draft_id, populate_existing=True)
    if draft is None:
        raise not_found()
    if revision is not None and draft.revision != revision:
        raise changed()
    return draft


def _refused(exc: EditError) -> DomainError:
    return service.conflict(exc.code, exc.message)


def _action(data: ChangeIn, day: date) -> Action:
    start = service.shift_start(day)
    arrive = data.arrive_at
    if arrive is not None and not start <= arrive <= start + timedelta(hours=24):
        raise DomainError("invalid_time", "Время рейса не относится к этой смене", status_code=422)
    return Action(
        kind=data.kind,
        trip=data.trip_id,
        other=data.other_id,
        driver=str(data.driver_id) if data.driver_id else None,
        item=str(data.item_id) if data.item_id else None,
        items=tuple(str(i) for i in data.item_ids),
        venue=str(data.venue_id) if data.venue_id else None,
        arrive_s=int((arrive - start).total_seconds()) if arrive else None,
    )


async def _roads_for(ctx: Context, a: Action) -> None:
    """Дороги внутри рейсов, которые заденет действие."""
    b = ctx.board
    keys = {a.trip, a.other}
    moving = {a.item, *a.items}
    keys |= {k for k, t in b.trips.items() if any(s.item in moving for s in t.stops)}
    extra = [s for t in b.trips.values() for s in t.stops if s.item in moving]
    extra += [s for _, s in b.loose.values() if s.item in moving]
    if a.kind in ("assign", "swap", "delete"):
        return
    for key in keys:
        if key in b.trips:
            t = b.trips[key]
            members = {s.item: s for s in [*t.stops, *extra]}
            await ctx.roads.inside(t.venue, list(members.values()))
    if a.kind == "add" and a.venue is not None and a.venue in ctx.roads.points and extra:
        await ctx.roads.inside(a.venue, extra)


async def change(
    db: AsyncSession,
    routing: RoutingProvider,
    *,
    actor: User,
    draft_id: uuid.UUID,
    data: ChangeIn,
) -> DraftOut:
    draft = await _take(db, draft_id, data.revision)
    ctx = await context(db, routing, draft)
    action = _action(data, draft.shift_date)
    await _roads_for(ctx, action)
    before = ctx.board.trips
    try:
        trips = edit.apply(ctx.board, action, uuid.uuid4().hex)
    except EditError as exc:
        raise _refused(exc) from exc
    stored = draft.trips
    ctx.seat(trips)
    after = dump(trips)
    # Для отмены храним только то, что действие изменило.
    undo = {k: stored.get(k) for k in {*stored, *after} if stored.get(k) != _json(after.get(k))}
    title = "; ".join(edit.changes(before, trips, ctx.board.names)) or "Без изменений"
    draft.history = [*draft.history, {"title": title, "undo": undo, "by": str(actor.id)}]
    _touch(draft, actor, after)
    out = await view(db, ctx)
    await db.commit()
    return out


def _json(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    return {**raw, "stops": list(raw["stops"]), "drop_s": list(raw["drop_s"])}


def _touch(draft: PlanDraft, actor: User, trips: dict[str, Any]) -> None:
    draft.trips = trips
    draft.revision += 1
    draft.updated_by, draft.updated_at = actor.id, clock.utcnow()


async def undo(
    db: AsyncSession, routing: RoutingProvider, *, actor: User, draft_id: uuid.UUID, revision: int
) -> DraftOut:
    draft = await _take(db, draft_id, revision)
    if not draft.history:
        raise service.conflict("nothing_to_undo", "Отменять нечего")
    last = draft.history[-1]
    trips = dict(draft.trips)
    for key, raw in last["undo"].items():
        if raw is None:
            trips.pop(key, None)
        else:
            trips[key] = raw
    draft.history = draft.history[:-1]
    _touch(draft, actor, trips)
    out = await view(db, await context(db, routing, draft))
    await db.commit()
    return out


async def discard(db: AsyncSession, *, actor: User, draft_id: uuid.UUID, ip: str) -> None:
    draft = await _take(db, draft_id, None)
    if draft.history:
        payload: dict[str, object] = {"actions": [h["title"] for h in draft.history]}
        await service.log(db, actor, "plan.edits_discarded", "plan_draft", draft.id, payload, ip)
    await db.delete(draft)
    await db.commit()


async def who_can(
    db: AsyncSession, routing: RoutingProvider, draft_id: uuid.UUID, trip_id: str
) -> list[CandidateOut]:
    draft = await db.get(PlanDraft, draft_id, populate_existing=True)
    if draft is None:
        raise not_found()
    ctx = await context(db, routing, draft)
    b = ctx.board
    if trip_id not in b.trips:
        raise service.conflict("trip_not_found", "Этого рейса уже нет")
    venue = b.trips[trip_id].venue
    homes: list[Key] = list(b.drivers)
    await ctx.roads.onward(b.trips)
    await load(routing, b.travel, ctx.roads.points, homes, [venue])
    try:
        found = edit.candidates(b, trip_id)
    except EditError as exc:
        raise _refused(exc) from exc
    out = [
        CandidateOut(
            driver_id=uuid.UUID(c.driver),
            full_name=b.names[c.driver],
            trips_count=c.trips,
            drive_s=c.drive_s,
            reasons=list(c.reasons),
            possible=c.possible,
        )
        for c in found
    ]
    for d in await company_service.drivers(db, draft.shift_date):
        if d.absent or not d.complete:
            why = f"Не работает: {d.reason}" if d.absent else "Нет дома или машины"
            out.append(
                CandidateOut(
                    driver_id=d.driver_id,
                    full_name=d.full_name,
                    trips_count=0,
                    drive_s=None,
                    reasons=[why],
                    possible=False,
                )
            )
    return out


async def publish(
    db: AsyncSession,
    routing: RoutingProvider,
    *,
    actor: User,
    draft_id: uuid.UUID,
    revision: int,
    confirmed: list[str],
    ip: str,
) -> PlanOut:
    draft = await _take(db, draft_id, revision)
    ctx = await context(db, routing, draft)
    b, day = ctx.board, draft.shift_date
    lines = edit.changes(ctx.base, b.trips, b.names)
    if not lines:
        raise service.conflict("nothing_to_publish", "Правок нет — публиковать нечего")
    for key in edit.touched(ctx.base, b.trips):
        if key in b.trips and b.finished(b.trips[key]):
            label = b.trips[key].label
            raise service.conflict(
                "trip_finished", f"Время рейса {label} уже прошло — измените или удалите его"
            )
    new, old = await fresh_warnings(ctx)
    missing = [w.text for w in new if w.text not in confirmed]
    if missing:
        raise DomainError(
            "warnings_not_confirmed",
            "Появились предупреждения — проверьте их и подтвердите",
            status_code=409,
            details={"warnings": missing},
        )
    start = service.shift_start(day)
    plan = await service.new_plan(db, day, service.FINAL, "published", ctx.world.fingerprint)
    plan.published_at, plan.published_by = clock.utcnow(), actor.id
    plan.warnings = [w.text for w in [*new, *old] if not w.live]
    groups = [*edit.by_driver(b.trips).values()]
    groups.append([t for t in b.trips.values() if t.driver is None])
    for route in groups:
        for seq, t in enumerate(route, start=1):
            row = PlanTrip(
                id=uuid.uuid4(),
                plan_id=plan.id,
                venue_id=uuid.UUID(t.venue),
                driver_id=uuid.UUID(t.driver) if t.driver else None,
                seq=seq,
                label=t.label[:220],
                arrive_at=start + timedelta(seconds=t.arrive_s),
                ready_at=start + timedelta(seconds=t.ready_s),
                end_at=start + timedelta(seconds=t.end_s),
                distance_m=t.distance_m,
                run_id=uuid.UUID(t.run),
                manual=t.manual,
                fixed_arrive=t.fixed_arrive,
            )
            db.add(row)
            await db.flush()
            db.add_all(
                PlanTripStop(
                    trip_id=row.id,
                    seq=i,
                    item_id=uuid.UUID(s.item),
                    eta=start + timedelta(seconds=eta),
                    exit_at=start + timedelta(seconds=s.exit_s),
                    lat=s.lat,
                    lon=s.lon,
                )
                for i, (s, eta) in enumerate(zip(t.stops, t.drop_s, strict=True), start=1)
            )
    payload: dict[str, object] = {
        "version": plan.version,
        "changes": lines,
        "confirmed": [w.text for w in new],
    }
    await service.log(db, actor, "plan.edits_published", "plan", plan.id, payload, ip)
    await db.execute(delete(Recommendation).where(Recommendation.plan_id == draft.base_plan_id))
    await db.delete(draft)
    await sync(db, plan)
    await db.commit()
    from app.notify.events import plan_published  # notify зависит от dispatch

    await plan_published(db, plan)
    return await service.view(db, plan)
