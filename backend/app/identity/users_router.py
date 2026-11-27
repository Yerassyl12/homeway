import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from app.identity import users_service
from app.identity.deps import CompanyAdmin, DbSession
from app.identity.models import Role
from app.identity.router import client_ip
from app.identity.schemas import (
    CreatedUserOut,
    CreateUserIn,
    TempPasswordOut,
    UpdateUserIn,
    UserListOut,
    UserOut,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("")
async def list_users(
    db: DbSession,
    _: CompanyAdmin,
    role: Role | None = None,
    active: bool | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserListOut:
    users, total = await users_service.list_users(
        db, role=role, active=active, q=q, limit=limit, offset=offset
    )
    return UserListOut(items=[UserOut.model_validate(u) for u in users], total=total)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> CreatedUserOut:
    user, temp_password = await users_service.admin_create_user(
        db,
        actor=actor,
        phone=body.phone,
        full_name=body.full_name,
        role=body.role,
        ip=client_ip(request),
    )
    return CreatedUserOut(user=UserOut.model_validate(user), temp_password=temp_password)


@router.patch("/{user_id}")
async def update_user(
    user_id: uuid.UUID, body: UpdateUserIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> UserOut:
    user = await users_service.update_user(
        db,
        actor=actor,
        user_id=user_id,
        full_name=body.full_name,
        phone=body.phone,
        ip=client_ip(request),
    )
    return UserOut.model_validate(user)


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> TempPasswordOut:
    temp_password = await users_service.reset_password(
        db, actor=actor, user_id=user_id, ip=client_ip(request)
    )
    return TempPasswordOut(temp_password=temp_password)


@router.post("/{user_id}/deactivate")
async def deactivate(
    user_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> UserOut:
    user = await users_service.set_active(
        db, actor=actor, user_id=user_id, active=False, ip=client_ip(request)
    )
    return UserOut.model_validate(user)


@router.post("/{user_id}/activate")
async def activate(
    user_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> UserOut:
    user = await users_service.set_active(
        db, actor=actor, user_id=user_id, active=True, ip=client_ip(request)
    )
    return UserOut.model_validate(user)
