import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.directory import employees_service as service
from app.directory.access import get_venue_for
from app.directory.schemas import EmployeeIn, EmployeeOut, EmployeeUpdateIn, ListOut
from app.identity.deps import AnyAdmin, CompanyAdmin, DbSession
from app.identity.router import client_ip

router = APIRouter(tags=["employees"])

Search = Annotated[str | None, Query(max_length=100)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/venues/{venue_id}/employees")
async def list_venue_employees(
    venue_id: uuid.UUID,
    db: DbSession,
    user: AnyAdmin,
    q: Search = None,
    active: bool | None = True,
    limit: Limit = 50,
    offset: Offset = 0,
) -> ListOut[EmployeeOut]:
    venue = await get_venue_for(db, user, venue_id)
    items, total = await service.list_employees(
        db, user=user, venue_id=venue.id, q=q, active=active, limit=limit, offset=offset
    )
    return ListOut(items=items, total=total)


@router.post("/venues/{venue_id}/employees", status_code=status.HTTP_201_CREATED)
async def create_employee(
    venue_id: uuid.UUID, body: EmployeeIn, request: Request, db: DbSession, actor: AnyAdmin
) -> EmployeeOut:
    return await service.create_employee(
        db, actor=actor, venue_id=venue_id, data=body, ip=client_ip(request)
    )


@router.get("/employees")
async def list_all_employees(
    db: DbSession,
    user: CompanyAdmin,
    venue_id: uuid.UUID | None = None,
    q: Search = None,
    active: bool | None = True,
    limit: Limit = 50,
    offset: Offset = 0,
) -> ListOut[EmployeeOut]:
    items, total = await service.list_employees(
        db, user=user, venue_id=venue_id, q=q, active=active, limit=limit, offset=offset
    )
    return ListOut(items=items, total=total)


@router.get("/employees/{employee_id}")
async def get_employee(employee_id: uuid.UUID, db: DbSession, user: AnyAdmin) -> EmployeeOut:
    return await service.get_employee(db, user=user, employee_id=employee_id)


@router.patch("/employees/{employee_id}")
async def update_employee(
    employee_id: uuid.UUID,
    body: EmployeeUpdateIn,
    request: Request,
    db: DbSession,
    actor: AnyAdmin,
) -> EmployeeOut:
    return await service.update_employee(
        db, actor=actor, employee_id=employee_id, data=body, ip=client_ip(request)
    )


@router.post("/employees/{employee_id}/deactivate")
async def deactivate_employee(
    employee_id: uuid.UUID, request: Request, db: DbSession, actor: AnyAdmin
) -> EmployeeOut:
    return await service.set_active(
        db, actor=actor, employee_id=employee_id, active=False, ip=client_ip(request)
    )


@router.post("/employees/{employee_id}/activate")
async def activate_employee(
    employee_id: uuid.UUID, request: Request, db: DbSession, actor: AnyAdmin
) -> EmployeeOut:
    return await service.set_active(
        db, actor=actor, employee_id=employee_id, active=True, ip=client_ip(request)
    )
