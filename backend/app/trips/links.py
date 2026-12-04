"""Ссылка персоналу: страница без входа. Отдаём только то, что нужно, чтобы выйти к машине."""

import secrets
import time
import uuid
from datetime import date, datetime, timedelta

from fastapi import status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.storage import Storage
from app.directory.access import get_venue_for
from app.directory.drivers_service import display_plate
from app.directory.models import Employee, Vehicle, Venue
from app.dispatch.models import Plan, PlanTrip, PlanTripStop
from app.geo.schemas import Point
from app.identity.models import User
from app.routing.provider import RoutingProvider, RoutingUnavailable
from app.shifts import rules
from app.shifts.models import NightRequestItem
from app.trips import steps
from app.trips.gps import last_point
from app.trips.models import TripLink, TripRun
from app.trips.schemas import PublicTripOut, VenueTripOut
from app.trips.service import current_trip, published

KEEP = timedelta(hours=12)  # после конца смены ссылка не открывается
LIMIT = 120  # запросов в минуту с одного адреса — страница опрашивает раз в 30 секунд
_hits: dict[str, list[float]] = {}


def gone() -> DomainError:
    return DomainError("link_not_found", "Ссылка не действует", status_code=404)


def throttle(ip: str) -> None:
    now = time.monotonic()
    recent = [t for t in _hits.get(ip, []) if now - t < 60]
    if len(recent) >= LIMIT:
        raise DomainError("too_many_requests", "Слишком часто, подождите минуту", status_code=429)
    recent.append(now)
    _hits[ip] = recent
    if len(_hits) > 10_000:  # память не растёт бесконечно
        _hits.clear()


def url(token: str) -> str:
    return f"{get_settings().public_url.rstrip('/')}/t/{token}"


async def token_for(db: AsyncSession, run_id: uuid.UUID, shift_date: date) -> str:
    """Токен рейса: создаётся один раз, при любой правке плана остаётся тем же."""
    await db.execute(
        insert(TripLink)
        .values(run_id=run_id, token=secrets.token_urlsafe(32), shift_date=shift_date)
        .on_conflict_do_nothing(index_elements=["run_id"])
    )
    return (await db.scalars(select(TripLink.token).where(TripLink.run_id == run_id))).one()


async def link_of_trip(db: AsyncSession, trip_id: uuid.UUID) -> str:
    trip = await db.get(PlanTrip, trip_id)
    found = await current_trip(db, trip.run_id) if trip else None
    if found is None:
        raise DomainError("trip_not_found", "Рейс не найден", status_code=404)
    token = await token_for(db, found[0].run_id, found[1].shift_date)
    await db.commit()
    return url(token)


async def _names(db: AsyncSession, trip_id: uuid.UUID) -> list[str]:
    return list(
        await db.scalars(
            select(Employee.full_name)
            .join(NightRequestItem, NightRequestItem.employee_id == Employee.id)
            .join(PlanTripStop, PlanTripStop.item_id == NightRequestItem.id)
            .where(PlanTripStop.trip_id == trip_id)
            .order_by(PlanTripStop.seq)
        )
    )


async def _link(db: AsyncSession, token: str) -> TripLink:
    link = await db.scalar(select(TripLink).where(TripLink.token == token))
    if link is None or clock.utcnow() > rules.shift_end(link.shift_date) + KEEP:
        raise gone()
    return link


async def public(
    db: AsyncSession, token: str, routing: RoutingProvider | None = None
) -> PublicTripOut:
    link = await _link(db, token)
    run = await db.get(TripRun, link.run_id)
    found = await current_trip(db, link.run_id)
    step = run.step if run else None
    if found is None or step in ("done", "cancelled"):
        # Рейс закончен или убран из плана: кто и на какой машине — больше не показываем.
        return PublicTripOut(status=step or "removed")
    trip, _ = found
    venue = await db.get_one(Venue, trip.venue_id)
    out = PublicTripOut(
        status=step or "planned",
        venue_name=venue.name,
        pickup_note=venue.pickup_note,
        meeting_at=trip.ready_at,
        arrive_at=trip.arrive_at,
        people=await _names(db, trip.id),
        has_photo=run is not None and run.photo_key is not None,
    )
    if trip.driver_id is not None:
        driver = await db.get_one(User, trip.driver_id)
        car = await db.scalar(select(Vehicle).where(Vehicle.driver_id == driver.id))
        out.driver_name, out.driver_phone = driver.full_name, driver.phone
        if car is not None:
            out.plate = display_plate(car.plate)
            out.car = car.make_model
            out.color = car.color
            out.has_car_photo = car.photo_key is not None
        if out.status in ("heading", "waiting"):
            await _where(db, routing, trip, venue, out)
    return out


FRESH = timedelta(minutes=2)
_eta: dict[uuid.UUID, tuple[datetime, int | None]] = {}  # рейс → (когда считали, минут)


async def _where(
    db: AsyncSession,
    routing: RoutingProvider | None,
    trip: PlanTrip,
    venue: Venue,
    out: PublicTripOut,
) -> None:
    """Машина на карте и «приедет через»: по дорогам от последней точки GPS до точки забора."""
    if trip.driver_id is None:
        return
    point = await last_point(db, trip.driver_id, rules.current_shift(trip.ready_at))
    now = clock.utcnow()
    if point is None or now - point.at > FRESH:
        return  # GPS устарел — лучше ничего, чем неправда
    out.car_lat, out.car_lon = round(point.lat, 5), round(point.lon, 5)
    out.car_seen_s = int((now - point.at).total_seconds())
    if out.status != "heading" or routing is None:
        return
    cached = _eta.get(trip.run_id)
    if cached and now - cached[0] < timedelta(seconds=30):
        out.eta_min = cached[1]
        return
    try:
        m = await routing.matrix(
            [Point(lat=point.lat, lon=point.lon)],
            [Point(lat=venue.pickup_lat, lon=venue.pickup_lon)],
        )
        seconds = m.durations_s[0][0]
        out.eta_min = None if seconds is None else max(1, -(-seconds // 60))
    except RoutingUnavailable:
        out.eta_min = None
    _eta[trip.run_id] = (now, out.eta_min)
    if len(_eta) > 5_000:
        _eta.clear()


async def photo(db: AsyncSession, token: str, which: str, storage: Storage) -> bytes:
    link = await _link(db, token)
    run = await db.get(TripRun, link.run_id)
    found = await current_trip(db, link.run_id)
    if found is None or (run is not None and run.step in ("done", "cancelled")):
        raise gone()
    key: str | None = None
    if which == "spot":
        key = run.photo_key if run else None
    elif found[0].driver_id is not None:
        key = await db.scalar(
            select(Vehicle.photo_key).where(Vehicle.driver_id == found[0].driver_id)
        )
    if key is None:
        raise DomainError("photo_not_found", "Фото нет", status_code=status.HTTP_404_NOT_FOUND)
    return await storage.read(key)


async def venue_trips(
    db: AsyncSession, *, user: User, venue_id: uuid.UUID, day: date
) -> list[VenueTripOut]:
    """Рейсы заведения в действующем плане — для «Поделиться»."""
    venue = await get_venue_for(db, user, venue_id)
    plan: Plan | None = await published(db, day)
    if plan is None:
        return []
    trips = list(
        await db.scalars(
            select(PlanTrip)
            .where(PlanTrip.plan_id == plan.id, PlanTrip.venue_id == venue.id)
            .order_by(PlanTrip.ready_at, PlanTrip.label)
        )
    )
    runs = {
        r.id: r
        for r in await db.scalars(select(TripRun).where(TripRun.id.in_([t.run_id for t in trips])))
    }
    out = []
    for t in trips:
        driver = await db.get(User, t.driver_id) if t.driver_id else None
        car = (
            await db.scalar(select(Vehicle).where(Vehicle.driver_id == driver.id))
            if driver
            else None
        )
        run = runs.get(t.run_id)
        car_at: tuple[float, float] | None = None
        if run is not None and run.step in steps.ACTIVE and t.driver_id is not None:
            last = await last_point(db, t.driver_id, day)
            if last is not None and clock.utcnow() - last.at <= FRESH:
                car_at = (round(last.lat, 5), round(last.lon, 5))
        out.append(
            VenueTripOut(
                trip_id=t.id,
                label=t.label,
                meeting_at=t.ready_at,
                step=run.step if run else None,
                driver_name=driver.full_name if driver else None,
                car=f"{car.make_model}, {car.color}, {display_plate(car.plate)}" if car else None,
                people=await _names(db, t.id),
                url=url(await token_for(db, t.run_id, day)),
                car_lat=car_at[0] if car_at else None,
                car_lon=car_at[1] if car_at else None,
            )
        )
    await db.commit()
    return out
