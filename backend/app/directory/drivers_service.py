"""Профили водителей, закреплённые заведения, машины и их фото."""

import re
import uuid
from typing import Any

from fastapi import status
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.errors import DomainError
from app.core.search import name_pattern, phone_digits
from app.core.storage import Storage
from app.directory.models import DriverPreferredVenue, DriverProfile, Vehicle, Venue
from app.directory.photos import process_photo
from app.directory.schemas import (
    DriverOut,
    DriverProfileIn,
    Location,
    VehicleIn,
    VehicleOut,
    VenueBriefOut,
)
from app.geo.schemas import LocationSource, Point
from app.geo.service import ensure_in_service_area, rounded
from app.identity.models import Role, User

# Кириллица, похожая на латиницу на номерах РК: «123 АВС 02» набирают и так.
_CYRILLIC_TO_LATIN = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")
_PLATE_RE = re.compile(r"^[0-9A-Z]{4,10}$")
_KZ_PLATE_RE = re.compile(r"^(\d{3})([A-Z]{2,3})(\d{2})$")


def normalize_plate(raw: str) -> str:
    plate = re.sub(r"[\s\-]", "", raw).upper().translate(_CYRILLIC_TO_LATIN)
    if not _PLATE_RE.fullmatch(plate):
        raise DomainError(
            "invalid_plate",
            "Госномер: только цифры и латинские буквы, например 123 ABC 02",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return plate


def display_plate(plate: str) -> str:
    match = _KZ_PLATE_RE.fullmatch(plate)
    return " ".join(match.groups()) if match else plate


def driver_not_found() -> DomainError:
    return DomainError(
        "driver_not_found", "Водитель не найден", status_code=status.HTTP_404_NOT_FOUND
    )


def vehicle_out(vehicle: Vehicle) -> VehicleOut:
    return VehicleOut(
        id=vehicle.id,
        plate=vehicle.plate,
        plate_display=display_plate(vehicle.plate),
        make_model=vehicle.make_model,
        color=vehicle.color,
        seats=vehicle.seats,
        has_photo=vehicle.photo_key is not None,
        updated_at=vehicle.updated_at,
    )


async def _get_driver_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise driver_not_found()
    if user.role != Role.DRIVER:
        raise DomainError(
            "not_a_driver",
            "Этот пользователь не водитель",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return user


async def _profile(db: AsyncSession, user_id: uuid.UUID, *, create: bool) -> DriverProfile | None:
    profile = await db.get(DriverProfile, user_id, populate_existing=True)
    if profile is None and create:
        profile = DriverProfile(user_id=user_id)
        db.add(profile)
        await db.flush()
    return profile


async def _vehicle(db: AsyncSession, driver_id: uuid.UUID) -> Vehicle | None:
    return await db.scalar(
        select(Vehicle)
        .where(Vehicle.driver_id == driver_id)
        .execution_options(populate_existing=True)
    )


async def _to_out(db: AsyncSession, users: list[User]) -> list[DriverOut]:
    ids = [u.id for u in users]
    profiles: dict[uuid.UUID, DriverProfile] = {}
    vehicles: dict[uuid.UUID, Vehicle] = {}
    preferred: dict[uuid.UUID, list[VenueBriefOut]] = {i: [] for i in ids}
    if ids:
        profiles = {
            p.user_id: p
            for p in await db.scalars(select(DriverProfile).where(DriverProfile.user_id.in_(ids)))
        }
        vehicles = {
            v.driver_id: v
            for v in await db.scalars(select(Vehicle).where(Vehicle.driver_id.in_(ids)))
            if v.driver_id is not None
        }
        rows = await db.execute(
            select(DriverPreferredVenue.driver_id, Venue.id, Venue.name)
            .join(Venue, Venue.id == DriverPreferredVenue.venue_id)
            .where(DriverPreferredVenue.driver_id.in_(ids))
            .order_by(Venue.name)
        )
        for driver_id, venue_id, name in rows:
            preferred[driver_id].append(VenueBriefOut(id=venue_id, name=name))

    result = []
    for user in users:
        profile = profiles.get(user.id)
        vehicle = vehicles.get(user.id)
        home = (
            Point(lat=profile.home_lat, lon=profile.home_lon)
            if profile and profile.home_lat is not None and profile.home_lon is not None
            else None
        )
        result.append(
            DriverOut(
                id=user.id,
                full_name=user.full_name,
                phone=user.phone,
                is_active=user.is_active,
                home=home,
                home_note=profile.home_note if profile else None,
                location_source=(
                    LocationSource(profile.location_source)
                    if profile and profile.location_source
                    else None
                ),
                source_link=profile.source_link if profile else None,
                notes=profile.notes if profile else None,
                preferred_venues=preferred[user.id],
                vehicle=vehicle_out(vehicle) if vehicle else None,
                complete=home is not None and vehicle is not None,
            )
        )
    return result


async def get_driver(db: AsyncSession, user_id: uuid.UUID) -> DriverOut:
    return (await _to_out(db, [await _get_driver_user(db, user_id)]))[0]


async def list_drivers(
    db: AsyncSession,
    *,
    q: str | None,
    complete: bool | None,
    active: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[DriverOut], int]:
    has_home = DriverProfile.home_lat.is_not(None)
    has_vehicle = Vehicle.id.is_not(None)
    conditions: list[ColumnElement[bool]] = [User.role == Role.DRIVER]
    if active is not None:
        conditions.append(User.is_active.is_(active))
    if complete is True:
        conditions.append(and_(has_home, has_vehicle))
    elif complete is False:
        conditions.append(or_(DriverProfile.home_lat.is_(None), Vehicle.id.is_(None)))
    if q and q.strip():
        condition: ColumnElement[bool] = or_(
            User.full_name.ilike(name_pattern(q), escape="\\"),
            Vehicle.plate.like(f"%{re.sub(r'[\s\-]', '', q).upper()}%"),
        )
        for digits in phone_digits(q):
            condition = or_(condition, User.phone.like(f"%{digits}%"))
        conditions.append(condition)

    base = (
        select(User)
        .outerjoin(DriverProfile, DriverProfile.user_id == User.id)
        .outerjoin(Vehicle, Vehicle.driver_id == User.id)
        .where(*conditions)
    )
    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    users = list(
        await db.scalars(base.order_by(User.full_name, User.id).limit(limit).offset(offset))
    )
    return await _to_out(db, users), total


async def put_profile(
    db: AsyncSession, *, actor: User, user_id: uuid.UUID, data: DriverProfileIn, ip: str
) -> DriverOut:
    user = await _get_driver_user(db, user_id)
    profile = await _profile(db, user.id, create=True)
    assert profile is not None  # noqa: S101 — create=True всегда возвращает профиль
    changes: dict[str, Any] = {}

    old_home = (
        Point(lat=profile.home_lat, lon=profile.home_lon)
        if profile.home_lat is not None and profile.home_lon is not None
        else None
    )
    if data.home is not None:
        ensure_in_service_area(data.home.point)
        new_home: Point | None = data.home.point
        profile.home_lat, profile.home_lon = data.home.point.lat, data.home.point.lon
        profile.location_source = data.home.source
        profile.source_link = (
            data.home.link if data.home.source == LocationSource.TWOGIS_LINK else None
        )
    else:
        new_home = None
        profile.home_lat = profile.home_lon = None
        profile.location_source = profile.source_link = None
    if old_home != new_home:
        changes["home"] = [rounded(old_home), rounded(new_home)]

    for field in ("home_note", "notes"):
        new = getattr(data, field) or None
        if new != getattr(profile, field):
            changes[field] = [getattr(profile, field), new]
            setattr(profile, field, new)

    wanted = set(data.preferred_venue_ids)
    if wanted:
        existing = set(await db.scalars(select(Venue.id).where(Venue.id.in_(wanted))))
        missing = wanted - existing
        if missing:
            raise DomainError(
                "venue_not_found",
                "Заведение не найдено",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details={"venue_ids": sorted(str(i) for i in missing)},
            )
    current = set(
        await db.scalars(
            select(DriverPreferredVenue.venue_id).where(DriverPreferredVenue.driver_id == user.id)
        )
    )
    added, removed = wanted - current, current - wanted
    for venue_id in removed:
        link = await db.get(DriverPreferredVenue, (user.id, venue_id))
        await db.delete(link)
    db.add_all(DriverPreferredVenue(driver_id=user.id, venue_id=v) for v in added)
    if added or removed:
        changes["preferred_venues"] = {
            "added": sorted(str(i) for i in added),
            "removed": sorted(str(i) for i in removed),
        }

    if changes:
        await record_event(
            db,
            actor=actor,
            action="driver_profile.updated",
            entity_type="driver",
            entity_id=str(user.id),
            payload={"changes": changes},
            ip=ip,
        )
    await db.commit()
    return await get_driver(db, user.id)


async def put_vehicle(
    db: AsyncSession, *, actor: User, user_id: uuid.UUID, data: VehicleIn, ip: str
) -> DriverOut:
    user = await _get_driver_user(db, user_id)
    if data.seats not in (4, 6):
        raise DomainError(
            "invalid_seats",
            "Мест в машине: 4 (легковая) или 6 (7-местная)",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    plate = normalize_plate(data.plate)
    await _profile(db, user.id, create=True)
    vehicle = await _vehicle(db, user.id)
    owner = await db.scalar(select(Vehicle.driver_id).where(Vehicle.plate == plate))
    if owner is not None and owner != user.id:
        raise DomainError(
            "plate_taken",
            "Машина с таким госномером уже есть у другого водителя",
            status_code=status.HTTP_409_CONFLICT,
        )

    fields = {
        "plate": plate,
        "make_model": data.make_model,
        "color": data.color,
        "seats": data.seats,
    }
    changes: dict[str, Any] = {}
    if vehicle is None:
        vehicle = Vehicle(driver_id=user.id, **fields)
        db.add(vehicle)
        changes = {k: [None, v] for k, v in fields.items()}
    else:
        for key, value in fields.items():
            if getattr(vehicle, key) != value:
                changes[key] = [getattr(vehicle, key), value]
                setattr(vehicle, key, value)
    if changes:
        await db.flush()
        await record_event(
            db,
            actor=actor,
            action="vehicle.updated",
            entity_type="vehicle",
            entity_id=str(vehicle.id),
            payload={"driver_id": str(user.id), "changes": changes},
            ip=ip,
        )
        await db.commit()
    return await get_driver(db, user.id)


async def put_my_home(
    db: AsyncSession, *, driver: User, home: Location, home_note: str | None, ip: str
) -> DriverOut:
    """Водитель сам меняет адрес дома. Остальное (предпочтения, заметки) — только админ."""
    ensure_in_service_area(home.point)
    profile = await _profile(db, driver.id, create=True)
    assert profile is not None  # noqa: S101 — create=True всегда возвращает профиль
    old = (
        Point(lat=profile.home_lat, lon=profile.home_lon)
        if profile.home_lat is not None and profile.home_lon is not None
        else None
    )
    profile.home_lat, profile.home_lon = home.point.lat, home.point.lon
    profile.location_source = home.source
    profile.source_link = home.link if home.source == LocationSource.TWOGIS_LINK else None
    profile.home_note = home_note or None
    await record_event(
        db,
        actor=driver,
        action="driver.home_updated",
        entity_type="driver",
        entity_id=str(driver.id),
        payload={"home": [rounded(old), rounded(home.point)], "by": "driver"},
        ip=ip,
    )
    await db.commit()
    return await get_driver(db, driver.id)


async def put_vehicle_photo(
    db: AsyncSession,
    *,
    actor: User,
    user_id: uuid.UUID,
    data: bytes,
    storage: Storage,
    ip: str,
) -> DriverOut:
    user = await _get_driver_user(db, user_id)
    vehicle = await _vehicle(db, user.id)
    if vehicle is None:
        raise DomainError(
            "vehicle_required",
            "Сначала заполните данные машины",
            status_code=status.HTTP_409_CONFLICT,
        )
    jpeg = process_photo(data)
    key = await storage.save(jpeg, suffix="jpg")
    old_key = vehicle.photo_key
    vehicle.photo_key = key
    await record_event(
        db,
        actor=actor,
        action="vehicle.photo_updated",
        entity_type="vehicle",
        entity_id=str(vehicle.id),
        payload={"driver_id": str(user.id), "bytes": len(jpeg)},
        ip=ip,
    )
    try:
        await db.commit()
    except Exception:
        await storage.delete(key)
        raise
    if old_key:
        await storage.delete(old_key)
    return await get_driver(db, user.id)


async def read_vehicle_photo(
    db: AsyncSession, *, user: User, vehicle_id: uuid.UUID, storage: Storage
) -> bytes:
    """Фото видят админ компании и водитель этой машины; остальным — как будто его нет."""
    vehicle = await db.get(Vehicle, vehicle_id)
    allowed = vehicle is not None and (
        user.role == Role.COMPANY_ADMIN or vehicle.driver_id == user.id
    )
    if vehicle is None or not allowed or vehicle.photo_key is None:
        raise DomainError("photo_not_found", "Фото нет", status_code=status.HTTP_404_NOT_FOUND)
    return await storage.read(vehicle.photo_key)
