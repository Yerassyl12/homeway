"""Перекрытия дорог: отметить, снять, какие действуют сейчас (для каждого расчёта маршрутов)."""

import json
import uuid
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import status
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core import clock
from app.core.errors import DomainError
from app.geo.schemas import Point
from app.geo.service import ensure_in_service_area, rounded
from app.identity.models import User
from app.routing.closures_models import ClosureSource, RoadClosure
from app.routing.provider import Ring

ALMATY = ZoneInfo("Asia/Almaty")
MORNING = time(8, 0)

Until = Literal["morning", "date", "forever"]


def next_morning(now: datetime) -> datetime:
    """Ближайшие 08:00 по Алматы после `now` (ночью — это сегодняшнее утро)."""
    local = now.astimezone(ALMATY)
    candidate = datetime.combine(local.date(), MORNING, tzinfo=ALMATY)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate


def closure_not_found() -> DomainError:
    return DomainError(
        "closure_not_found", "Перекрытие не найдено", status_code=status.HTTP_404_NOT_FOUND
    )


def is_active(now: datetime) -> ColumnElement[bool]:
    return and_(
        RoadClosure.starts_at <= now,
        RoadClosure.ended_at.is_(None),
        or_(RoadClosure.ends_at.is_(None), RoadClosure.ends_at > now),
    )


async def create_closure(
    db: AsyncSession,
    *,
    actor: User,
    center: Point,
    radius_m: int,
    reason: str,
    until: Until,
    ends_at: datetime | None,
    source: ClosureSource,
    ip: str,
) -> RoadClosure:
    ensure_in_service_area(center)
    now = clock.utcnow()
    if until == "morning":
        ends_at = next_morning(now)
    elif until == "forever":
        ends_at = None
    elif ends_at is None or ends_at <= now:
        raise DomainError(
            "invalid_ends_at",
            "Укажите дату окончания в будущем",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    closure = RoadClosure(
        center_lat=center.lat,
        center_lon=center.lon,
        radius_m=radius_m,
        reason=reason,
        starts_at=now,
        ends_at=ends_at,
        source=source,
        created_by=actor.id,
    )
    db.add(closure)
    await db.flush()
    await record_event(
        db,
        actor=actor,
        action="road_closure.created",
        entity_type="road_closure",
        entity_id=str(closure.id),
        payload={
            "center": rounded(center),
            "radius_m": radius_m,
            "reason": reason,
            "ends_at": ends_at.isoformat() if ends_at else None,
            "source": source,
        },
        ip=ip,
    )
    await db.commit()
    await db.refresh(closure)
    return closure


async def end_closure(
    db: AsyncSession, *, actor: User, closure_id: uuid.UUID, ip: str
) -> RoadClosure:
    closure = await db.get(RoadClosure, closure_id, populate_existing=True)
    if closure is None:
        raise closure_not_found()
    now = clock.utcnow()
    still_active = closure.ended_at is None and (closure.ends_at is None or closure.ends_at > now)
    if still_active:
        closure.ended_at = now
        closure.ended_by = actor.id
        await record_event(
            db,
            actor=actor,
            action="road_closure.ended",
            entity_type="road_closure",
            entity_id=str(closure.id),
            payload={"reason": closure.reason},
            ip=ip,
        )
        await db.commit()
        await db.refresh(closure)
    return closure


async def list_closures(
    db: AsyncSession, *, state: Literal["active", "past"], limit: int
) -> list[RoadClosure]:
    now = clock.utcnow()
    condition = is_active(now) if state == "active" else ~is_active(now)
    order = RoadClosure.created_at.desc()
    rows = await db.scalars(select(RoadClosure).where(condition).order_by(order).limit(limit))
    return list(rows)


async def active_rings(db: AsyncSession, at: datetime | None = None) -> list[Ring]:
    """Многоугольники действующих перекрытий в формате для Valhalla: [(lon, lat), …]."""
    now = at or clock.utcnow()
    rows = await db.scalars(
        select(func.ST_AsGeoJSON(RoadClosure.area)).where(is_active(now)).order_by(RoadClosure.id)
    )
    rings: list[Ring] = []
    for geojson in rows:
        exterior = json.loads(geojson)["coordinates"][0]
        rings.append([(float(lon), float(lat)) for lon, lat in exterior])
    return rings


async def count_active(db: AsyncSession) -> int:
    return (
        await db.scalar(
            select(func.count()).select_from(RoadClosure).where(is_active(clock.utcnow()))
        )
        or 0
    )
