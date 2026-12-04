import asyncio
import uuid
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query, Response

from app.archive import excel, service
from app.archive.schemas import ArchiveTrip, Summary
from app.directory.access import get_venue_for
from app.identity.deps import AnyAdmin, CompanyAdmin, DbSession, Driver

router = APIRouter(tags=["archive"])
From = Annotated[date, Query(alias="from")]
To = Annotated[date, Query(alias="to")]


@router.get("/me/archive")
async def my_archive(start: From, end: To, db: DbSession, driver: Driver) -> list[ArchiveTrip]:
    return await service.trips(db, start, end, driver_id=driver.id)


@router.get("/venues/{venue_id}/archive")
async def venue_archive(
    venue_id: uuid.UUID, start: From, end: To, db: DbSession, user: AnyAdmin
) -> list[ArchiveTrip]:
    venue = await get_venue_for(db, user, venue_id)
    return await service.trips(db, start, end, venue_id=venue.id)


@router.get("/archive/trips")
async def all_trips(
    start: From,
    end: To,
    db: DbSession,
    _: CompanyAdmin,
    driver_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> list[ArchiveTrip]:
    return await service.trips(db, start, end, driver_id=driver_id, venue_id=venue_id)


@router.get("/archive/summary")
async def summary(
    start: From,
    end: To,
    db: DbSession,
    _: CompanyAdmin,
    driver_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> Summary:
    items = await service.trips(db, start, end, driver_id=driver_id, venue_id=venue_id)
    return service.summary(items)


@router.get("/archive/export.xlsx")
async def export(
    start: From,
    end: To,
    db: DbSession,
    _: CompanyAdmin,
    driver_id: uuid.UUID | None = None,
    venue_id: uuid.UUID | None = None,
) -> Response:
    items = await service.trips(db, start, end, driver_id=driver_id, venue_id=venue_id)
    data = await asyncio.to_thread(excel.build, items, service.summary(items))
    name = quote(f"homeway-архив-{start}-{end}.xlsx")
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )
