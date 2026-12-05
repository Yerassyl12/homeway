import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, UploadFile
from pydantic import BaseModel

from app.core.storage import Storage, get_storage
from app.directory import drivers_service as service
from app.directory.photos import MAX_BYTES
from app.directory.schemas import DriverOut, DriverProfileIn, ListOut, Location, Note, VehicleIn
from app.identity.deps import CompanyAdmin, DbSession, Driver, current_user
from app.identity.models import User
from app.identity.router import client_ip

router = APIRouter(tags=["drivers"])

StorageDep = Annotated[Storage, Depends(get_storage)]


@router.get("/drivers")
async def list_drivers(
    db: DbSession,
    _: CompanyAdmin,
    q: Annotated[str | None, Query(max_length=100)] = None,
    complete: bool | None = None,
    active: bool | None = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ListOut[DriverOut]:
    items, total = await service.list_drivers(
        db, q=q, complete=complete, active=active, limit=limit, offset=offset
    )
    return ListOut(items=items, total=total)


@router.get("/drivers/{user_id}/profile")
async def get_profile(user_id: uuid.UUID, db: DbSession, _: CompanyAdmin) -> DriverOut:
    return await service.get_driver(db, user_id)


@router.put("/drivers/{user_id}/profile")
async def put_profile(
    user_id: uuid.UUID, body: DriverProfileIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> DriverOut:
    return await service.put_profile(
        db, actor=actor, user_id=user_id, data=body, ip=client_ip(request)
    )


@router.put("/drivers/{user_id}/vehicle")
async def put_vehicle(
    user_id: uuid.UUID, body: VehicleIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> DriverOut:
    return await service.put_vehicle(
        db, actor=actor, user_id=user_id, data=body, ip=client_ip(request)
    )


@router.put("/drivers/{user_id}/vehicle/photo")
async def put_vehicle_photo(
    user_id: uuid.UUID,
    photo: UploadFile,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
    storage: StorageDep,
) -> DriverOut:
    data = await photo.read(MAX_BYTES + 1)  # лишний байт — чтобы заметить превышение
    return await service.put_vehicle_photo(
        db, actor=actor, user_id=user_id, data=data, storage=storage, ip=client_ip(request)
    )


@router.get(
    "/vehicles/{vehicle_id}/photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def get_vehicle_photo(
    vehicle_id: uuid.UUID,
    db: DbSession,
    user: Annotated[User, Depends(current_user)],
    storage: StorageDep,
) -> Response:
    data = await service.read_vehicle_photo(db, user=user, vehicle_id=vehicle_id, storage=storage)
    return Response(
        data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"}
    )


@router.get("/me/driver-profile")
async def my_driver_profile(db: DbSession, user: Driver) -> DriverOut:
    return await service.get_driver(db, user.id)


class MyHomeIn(BaseModel):
    home: Location
    home_note: Note | None = None


@router.put("/me/home")
async def put_my_home(body: MyHomeIn, request: Request, db: DbSession, user: Driver) -> DriverOut:
    """Водитель сам меняет адрес дома (после смены его везут/он едет сюда)."""
    return await service.put_my_home(
        db, driver=user, home=body.home, home_note=body.home_note, ip=client_ip(request)
    )


@router.put("/me/vehicle/photo")
async def put_my_vehicle_photo(
    photo: UploadFile, request: Request, db: DbSession, user: Driver, storage: StorageDep
) -> DriverOut:
    """Водитель сам загружает фото своей машины — без одобрения админа (решено 2026-12-05)."""
    data = await photo.read(MAX_BYTES + 1)
    return await service.put_vehicle_photo(
        db, actor=user, user_id=user.id, data=data, storage=storage, ip=client_ip(request)
    )
