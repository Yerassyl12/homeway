import uuid

from fastapi import APIRouter, Request, status

from app.identity.deps import AnyAdmin, DbSession
from app.identity.router import client_ip
from app.shifts import service
from app.shifts.schemas import AnswerIn, ItemIn, ItemUpdateIn, ShiftOut

router = APIRouter(tags=["shifts"])


@router.get("/venues/{venue_id}/shifts/{shift_date}")
async def get_shift(
    venue_id: uuid.UUID, shift_date: str, db: DbSession, user: AnyAdmin
) -> ShiftOut:
    """Заявка заведения на смену: ответ, люди, сроки и что сейчас можно делать."""
    return await service.view(
        db, user=user, venue_id=venue_id, shift_date=service.parse_shift_date(shift_date)
    )


@router.put("/venues/{venue_id}/shifts/{shift_date}/answer")
async def answer(
    venue_id: uuid.UUID,
    shift_date: str,
    body: AnswerIn,
    request: Request,
    db: DbSession,
    user: AnyAdmin,
) -> ShiftOut:
    return await service.answer(
        db,
        user=user,
        venue_id=venue_id,
        shift_date=service.parse_shift_date(shift_date),
        data=body,
        ip=client_ip(request),
    )


@router.post("/venues/{venue_id}/shifts/{shift_date}/items", status_code=status.HTTP_201_CREATED)
async def add_item(
    venue_id: uuid.UUID,
    shift_date: str,
    body: ItemIn,
    request: Request,
    db: DbSession,
    user: AnyAdmin,
) -> ShiftOut:
    return await service.add_item(
        db,
        user=user,
        venue_id=venue_id,
        shift_date=service.parse_shift_date(shift_date),
        data=body,
        ip=client_ip(request),
    )


@router.patch("/shift-items/{item_id}")
async def update_item(
    item_id: uuid.UUID, body: ItemUpdateIn, request: Request, db: DbSession, user: AnyAdmin
) -> ShiftOut:
    return await service.update_item(
        db, user=user, item_id=item_id, data=body, ip=client_ip(request)
    )


@router.post("/shift-items/{item_id}/cancel")
async def cancel_item(
    item_id: uuid.UUID, request: Request, db: DbSession, user: AnyAdmin
) -> ShiftOut:
    return await service.cancel_item(db, user=user, item_id=item_id, ip=client_ip(request))
