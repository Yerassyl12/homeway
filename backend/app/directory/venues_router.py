import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.directory import venues_service as service
from app.directory.access import get_venue_for
from app.directory.models import Venue
from app.directory.schemas import (
    ListOut,
    VenueAdminsIn,
    VenueBriefOut,
    VenueIn,
    VenueOut,
    VenueUpdateIn,
)
from app.identity.deps import AnyAdmin, CompanyAdmin, DbSession
from app.identity.router import client_ip

router = APIRouter(tags=["venues"])


async def _one(db: DbSession, venue: Venue) -> VenueOut:
    return (await service.to_out(db, [venue]))[0]


@router.get("/venues")
async def list_venues(
    db: DbSession,
    user: AnyAdmin,
    q: Annotated[str | None, Query(max_length=100)] = None,
    active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ListOut[VenueOut]:
    venues, total = await service.list_venues(
        db, user=user, q=q, active=active, limit=limit, offset=offset
    )
    return ListOut(items=await service.to_out(db, venues), total=total)


@router.post("/venues", status_code=status.HTTP_201_CREATED)
async def create_venue(
    body: VenueIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> VenueOut:
    venue = await service.create_venue(db, actor=actor, data=body, ip=client_ip(request))
    return await _one(db, venue)


@router.get("/venues/{venue_id}")
async def get_venue(venue_id: uuid.UUID, db: DbSession, user: AnyAdmin) -> VenueOut:
    return await _one(db, await get_venue_for(db, user, venue_id))


@router.patch("/venues/{venue_id}")
async def update_venue(
    venue_id: uuid.UUID, body: VenueUpdateIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> VenueOut:
    venue = await service.update_venue(
        db, actor=actor, venue_id=venue_id, data=body, ip=client_ip(request)
    )
    return await _one(db, venue)


@router.post("/venues/{venue_id}/deactivate")
async def deactivate_venue(
    venue_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> VenueOut:
    venue = await service.set_active(
        db, actor=actor, venue_id=venue_id, active=False, ip=client_ip(request)
    )
    return await _one(db, venue)


@router.post("/venues/{venue_id}/activate")
async def activate_venue(
    venue_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> VenueOut:
    venue = await service.set_active(
        db, actor=actor, venue_id=venue_id, active=True, ip=client_ip(request)
    )
    return await _one(db, venue)


@router.put("/venues/{venue_id}/admins")
async def set_admins(
    venue_id: uuid.UUID, body: VenueAdminsIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> VenueOut:
    venue = await service.set_admins(
        db, actor=actor, venue_id=venue_id, data=body, ip=client_ip(request)
    )
    return await _one(db, venue)


@router.get("/me/venues")
async def my_venues(db: DbSession, user: AnyAdmin) -> list[VenueBriefOut]:
    """Заведения для переключателя в приложении админа заведения (только активные)."""
    venues, _ = await service.list_venues(db, user=user, q=None, active=True, limit=200, offset=0)
    return [VenueBriefOut(id=v.id, name=v.name) for v in venues]
