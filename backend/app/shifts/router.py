import uuid
from datetime import datetime

from fastapi import APIRouter, Request, Response, status

from app.identity.deps import AnyAdmin, CompanyAdmin, DbSession
from app.identity.router import client_ip
from app.shifts import company_service, service
from app.shifts.schemas import (
    AbsenceIn,
    AnswerIn,
    DriverShiftOut,
    ItemIn,
    ItemUpdateIn,
    LateAnswerOut,
    ShiftInputOut,
    ShiftOut,
    ShiftSummaryOut,
)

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


@router.get("/shifts/{shift_date}")
async def shift_summary(shift_date: str, db: DbSession, _: CompanyAdmin) -> ShiftSummaryOut:
    """Сводка по всем заведениям: кто ответил вовремя, поздно, кто не ответил."""
    return await company_service.summary(db, service.parse_shift_date(shift_date))


@router.get("/shifts/{shift_date}/late")
async def late_answers(
    shift_date: str, db: DbSession, _: CompanyAdmin, since: datetime | None = None
) -> list[LateAnswerOut]:
    return await company_service.late_answers(db, service.parse_shift_date(shift_date), since)


@router.get("/shifts/{shift_date}/drivers")
async def shift_drivers(shift_date: str, db: DbSession, _: CompanyAdmin) -> list[DriverShiftOut]:
    return await company_service.drivers(db, service.parse_shift_date(shift_date))


@router.put("/shifts/{shift_date}/absences/{driver_id}", status_code=status.HTTP_204_NO_CONTENT)
async def set_absent(
    shift_date: str,
    driver_id: uuid.UUID,
    body: AbsenceIn,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
) -> Response:
    await company_service.set_absent(
        db,
        actor=actor,
        shift_date=service.parse_shift_date(shift_date),
        driver_id=driver_id,
        reason=body.reason,
        ip=client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/shifts/{shift_date}/absences/{driver_id}", status_code=status.HTTP_204_NO_CONTENT)
async def clear_absent(
    shift_date: str, driver_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> Response:
    await company_service.clear_absent(
        db,
        actor=actor,
        shift_date=service.parse_shift_date(shift_date),
        driver_id=driver_id,
        ip=client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/shifts/{shift_date}/input")
async def shift_input(shift_date: str, db: DbSession, _: CompanyAdmin) -> ShiftInputOut:
    """Данные для плана смены (dispatch)."""
    return await company_service.shift_input(db, service.parse_shift_date(shift_date))
