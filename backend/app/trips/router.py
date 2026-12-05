import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, UploadFile
from pydantic import BaseModel

from app.core.storage import Storage, get_storage
from app.directory.photos import MAX_BYTES
from app.identity.deps import AnyAdmin, CompanyAdmin, DbSession, Driver, current_user
from app.identity.models import User
from app.identity.router import client_ip
from app.routing.cache import CachedRouting
from app.routing.deps import Routing
from app.shifts.service import parse_shift_date
from app.trips import drops, gps, links, service
from app.trips.schemas import (
    AckIn,
    ContactIn,
    ContactOut,
    EventOut,
    EventsIn,
    GpsIn,
    GpsOut,
    LinkOut,
    LiveOut,
    MyShiftOut,
    PositionOut,
    PublicTripOut,
    StepIn,
    VenueTripOut,
)

router = APIRouter(tags=["trips"])

StorageDep = Annotated[Storage, Depends(get_storage)]
AnyUser = Annotated[User, Depends(current_user)]


@router.get("/me/shift/{shift_date}")
async def my_shift(shift_date: str, db: DbSession, driver: Driver) -> MyShiftOut:
    """Водителю: число рейсов (с 18:00) и, после публикации, рейсы с адресами и шагами."""
    return await service.my_shift(db, driver=driver, day=parse_shift_date(shift_date))


@router.post("/me/trip-events")
async def trip_events(
    body: EventsIn, request: Request, db: DbSession, driver: Driver
) -> list[EventOut]:
    return await service.events(db, driver=driver, data=body, ip=client_ip(request))


@router.put("/me/runs/{run_id}/photo", status_code=204)
async def put_photo(
    run_id: uuid.UUID, photo: UploadFile, db: DbSession, driver: Driver, storage: StorageDep
) -> Response:
    data = await photo.read(MAX_BYTES + 1)
    await service.save_photo(db, driver=driver, run_id=run_id, data=data, storage=storage)
    return Response(status_code=204)


@router.post("/me/plan-acks", status_code=204)
async def plan_ack(body: AckIn, db: DbSession, driver: Driver) -> Response:
    await service.ack(db, driver=driver, day=body.shift_date, plan_id=body.plan_id)
    return Response(status_code=204)


@router.get("/shifts/{shift_date}/live")
async def live(shift_date: str, db: DbSession, _: CompanyAdmin, routing: Routing) -> LiveOut:
    return await service.live(db, CachedRouting(routing), parse_shift_date(shift_date))


@router.post("/plan-trips/{trip_id}/step", status_code=204)
async def admin_step(
    trip_id: uuid.UUID, body: StepIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> Response:
    await service.admin_step(db, actor=actor, trip_id=trip_id, data=body, ip=client_ip(request))
    return Response(status_code=204)


@router.post("/runs/{run_id}/resolve-stop", status_code=204)
async def resolve_stop(
    run_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> Response:
    await service.resolve_stop(db, actor=actor, run_id=run_id, ip=client_ip(request))
    return Response(status_code=204)


@router.get("/runs/{run_id}/photo")
async def get_photo(
    run_id: uuid.UUID, db: DbSession, user: AnyUser, storage: StorageDep
) -> Response:
    data = await service.read_photo(db, user=user, run_id=run_id, storage=storage)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/company/contact")
async def get_contact(db: DbSession, _: AnyUser) -> ContactOut:
    return await service.get_contact(db)


@router.put("/company/contact")
async def put_contact(
    body: ContactIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> ContactOut:
    return await service.put_contact(db, actor=actor, phone=body.phone, ip=client_ip(request))


# --- Ссылка персоналу ----------------------------------------------------------------------------

NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@router.get("/public/trips/{token}")
async def public_trip(
    token: str, request: Request, response: Response, db: DbSession, routing: Routing
) -> PublicTripOut:
    """Без входа: только по ссылке. Чужая, старая и выдуманная ссылки выглядят одинаково."""
    links.throttle(client_ip(request))
    response.headers.update(NO_STORE)
    return await links.public(db, token[:64], CachedRouting(routing))


@router.get("/public/trips/{token}/{which}")
async def public_photo(
    token: str, which: str, request: Request, db: DbSession, storage: StorageDep
) -> Response:
    links.throttle(client_ip(request))
    if which not in ("spot", "car"):
        raise links.gone()
    data = await links.photo(db, token[:64], which, storage)
    return Response(data, media_type="image/jpeg", headers=NO_STORE)


@router.get("/venues/{venue_id}/shifts/{shift_date}/trips")
async def venue_trips(
    venue_id: uuid.UUID, shift_date: str, db: DbSession, user: AnyAdmin
) -> list[VenueTripOut]:
    return await links.venue_trips(
        db, user=user, venue_id=venue_id, day=parse_shift_date(shift_date)
    )


@router.get("/plan-trips/{trip_id}/link")
async def trip_link(trip_id: uuid.UUID, db: DbSession, _: CompanyAdmin) -> LinkOut:
    return LinkOut(url=await links.link_of_trip(db, trip_id))


# --- GPS -----------------------------------------------------------------------------------------


@router.post("/me/gps")
async def send_gps(body: GpsIn, db: DbSession, driver: Driver) -> GpsOut:
    """Пачка точек. Сервер сам отбрасывает точки вне смены — телефону хранить их не нужно."""
    return await gps.receive(db, driver=driver, data=body)


@router.get("/shifts/{shift_date}/positions")
async def positions(shift_date: str, db: DbSession, _: CompanyAdmin) -> list[PositionOut]:
    return await gps.positions(db, parse_shift_date(shift_date))


class DropIn(BaseModel):
    dropped: bool


@router.post("/plan-trips/{trip_id}/people/{item_id}/drop", status_code=204)
async def fix_drop(
    trip_id: uuid.UUID, item_id: uuid.UUID, body: DropIn, db: DbSession, actor: CompanyAdmin
) -> Response:
    """Админ исправляет высадку (например, «не подтверждено GPS» → высажен)."""
    await drops.fix(db, actor=actor, trip_id=trip_id, item_id=item_id, dropped=body.dropped)
    return Response(status_code=204)
