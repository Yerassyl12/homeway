"""Заведения и их админы."""

import uuid
from typing import Any

from fastapi import status
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.errors import DomainError
from app.core.search import name_pattern
from app.directory.access import get_venue_for, visible_venues
from app.directory.models import Employee, Venue, VenueAdmin
from app.directory.schemas import PersonOut, VenueAdminsIn, VenueIn, VenueOut, VenueUpdateIn
from app.geo.schemas import Point
from app.geo.service import ensure_in_service_area, rounded
from app.identity.models import Role, User


def venue_point(venue: Venue) -> Point:
    return Point(lat=venue.pickup_lat, lon=venue.pickup_lon)


async def to_out(db: AsyncSession, venues: list[Venue]) -> list[VenueOut]:
    """Заведения + их админы + число активных сотрудников — тремя запросами на весь список."""
    ids = [v.id for v in venues]
    admins: dict[uuid.UUID, list[PersonOut]] = {i: [] for i in ids}
    counts: dict[uuid.UUID, int] = {}
    if ids:
        rows = await db.execute(
            select(VenueAdmin.venue_id, User.id, User.full_name, User.phone)
            .join(User, User.id == VenueAdmin.user_id)
            .where(VenueAdmin.venue_id.in_(ids))
            .order_by(User.full_name)
        )
        for venue_id, user_id, full_name, phone in rows:
            admins[venue_id].append(PersonOut(id=user_id, full_name=full_name, phone=phone))
        count_rows = await db.execute(
            select(Employee.venue_id, func.count())
            .where(Employee.venue_id.in_(ids), Employee.is_active.is_(True))
            .group_by(Employee.venue_id)
        )
        counts = {venue_id: n for venue_id, n in count_rows}
    return [
        VenueOut(
            id=v.id,
            name=v.name,
            kind=v.kind,
            address_text=v.address_text,
            pickup=venue_point(v),
            pickup_note=v.pickup_note,
            is_active=v.is_active,
            admins=admins[v.id],
            employees_count=counts.get(v.id, 0),
            created_at=v.created_at,
            updated_at=v.updated_at,
        )
        for v in venues
    ]


async def list_venues(
    db: AsyncSession,
    *,
    user: User,
    q: str | None,
    active: bool | None,
    limit: int,
    offset: int,
) -> tuple[list[Venue], int]:
    conditions: list[ColumnElement[bool]] = [visible_venues(user, Venue.id)]
    if active is not None:
        conditions.append(Venue.is_active.is_(active))
    if q and q.strip():
        pattern = name_pattern(q)
        conditions.append(
            or_(
                Venue.name.ilike(pattern, escape="\\"),
                Venue.address_text.ilike(pattern, escape="\\"),
            )
        )
    total = await db.scalar(select(func.count()).select_from(Venue).where(*conditions)) or 0
    rows = await db.scalars(
        select(Venue).where(*conditions).order_by(Venue.name, Venue.id).limit(limit).offset(offset)
    )
    return list(rows), total


async def create_venue(db: AsyncSession, *, actor: User, data: VenueIn, ip: str) -> Venue:
    ensure_in_service_area(data.pickup)
    venue = Venue(
        name=data.name,
        kind=data.kind,
        address_text=data.address_text,
        pickup_lat=data.pickup.lat,
        pickup_lon=data.pickup.lon,
        pickup_note=data.pickup_note or None,
    )
    db.add(venue)
    await db.flush()
    await record_event(
        db,
        actor=actor,
        action="venue.created",
        entity_type="venue",
        entity_id=str(venue.id),
        payload={"name": venue.name, "kind": venue.kind, "pickup": rounded(data.pickup)},
        ip=ip,
    )
    await db.commit()
    await db.refresh(venue)
    return venue


async def update_venue(
    db: AsyncSession, *, actor: User, venue_id: uuid.UUID, data: VenueUpdateIn, ip: str
) -> Venue:
    venue = await get_venue_for(db, actor, venue_id)
    changes: dict[str, Any] = {}
    for field in ("name", "kind", "address_text"):
        new = getattr(data, field)
        if new is not None and new != getattr(venue, field):
            changes[field] = [getattr(venue, field), new]
            setattr(venue, field, new)
    if "pickup_note" in data.model_fields_set:
        note = data.pickup_note or None
        if note != venue.pickup_note:
            changes["pickup_note"] = [venue.pickup_note, note]
            venue.pickup_note = note
    if data.pickup is not None:
        ensure_in_service_area(data.pickup)
        old = venue_point(venue)
        if (old.lat, old.lon) != (data.pickup.lat, data.pickup.lon):
            changes["pickup"] = [rounded(old), rounded(data.pickup)]
            venue.pickup_lat, venue.pickup_lon = data.pickup.lat, data.pickup.lon

    if changes:
        await record_event(
            db,
            actor=actor,
            action="venue.updated",
            entity_type="venue",
            entity_id=str(venue.id),
            payload={"changes": changes},
            ip=ip,
        )
        await db.commit()
        await db.refresh(venue)
    return venue


async def set_active(
    db: AsyncSession, *, actor: User, venue_id: uuid.UUID, active: bool, ip: str
) -> Venue:
    venue = await get_venue_for(db, actor, venue_id)
    if venue.is_active != active:
        venue.is_active = active
        await record_event(
            db,
            actor=actor,
            action="venue.activated" if active else "venue.deactivated",
            entity_type="venue",
            entity_id=str(venue.id),
            ip=ip,
        )
        await db.commit()
        await db.refresh(venue)
    return venue


async def set_admins(
    db: AsyncSession, *, actor: User, venue_id: uuid.UUID, data: VenueAdminsIn, ip: str
) -> Venue:
    venue = await get_venue_for(db, actor, venue_id)
    wanted = set(data.user_ids)
    if wanted:
        roles = dict(
            (await db.execute(select(User.id, User.role).where(User.id.in_(wanted)))).all()
        )
        wrong = [str(i) for i in wanted if roles.get(i) != Role.VENUE_ADMIN]
        if wrong:
            raise DomainError(
                "not_a_venue_admin",
                "Админом заведения можно назначить только пользователя с ролью «админ заведения»",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details={"user_ids": wrong},
            )
    current = set(
        await db.scalars(select(VenueAdmin.user_id).where(VenueAdmin.venue_id == venue.id))
    )
    added, removed = wanted - current, current - wanted
    if added or removed:
        for user_id in removed:
            admin = await db.get(VenueAdmin, (venue.id, user_id))
            await db.delete(admin)
        db.add_all(VenueAdmin(venue_id=venue.id, user_id=user_id) for user_id in added)
        await record_event(
            db,
            actor=actor,
            action="venue.admins_changed",
            entity_type="venue",
            entity_id=str(venue.id),
            payload={
                "added": sorted(str(i) for i in added),
                "removed": sorted(str(i) for i in removed),
            },
            ip=ip,
        )
        await db.commit()
    return venue
