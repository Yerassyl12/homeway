import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, select

from app.audit.models import AuditEvent
from app.identity.deps import CompanyAdmin, DbSession
from app.identity.models import User

router = APIRouter(prefix="/audit-events", tags=["audit"])


class AuditEventOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_role: str | None
    actor_name: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    payload: dict[str, Any]
    ip: str | None


class AuditEventListOut(BaseModel):
    items: list[AuditEventOut]
    # Передайте в before_id, чтобы получить следующую (более старую) страницу.
    next_before_id: int | None


@router.get("")
async def list_audit_events(
    db: DbSession,
    _: CompanyAdmin,
    actor: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    entity_type: Annotated[str | None, Query(max_length=32)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
    before_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditEventListOut:
    conditions: list[ColumnElement[bool]] = []
    if actor is not None:
        conditions.append(AuditEvent.actor_user_id == actor)
    if action:
        conditions.append(AuditEvent.action == action)
    if entity_type:
        conditions.append(AuditEvent.entity_type == entity_type)
    if entity_id:
        conditions.append(AuditEvent.entity_id == entity_id)
    if from_ is not None:
        conditions.append(AuditEvent.occurred_at >= from_)
    if to is not None:
        conditions.append(AuditEvent.occurred_at < to)
    if before_id is not None:
        conditions.append(AuditEvent.id < before_id)

    rows = (
        await db.execute(
            select(AuditEvent, User.full_name)
            .outerjoin(User, User.id == AuditEvent.actor_user_id)
            .where(*conditions)
            .order_by(AuditEvent.id.desc())
            .limit(limit + 1)
        )
    ).all()

    items = [
        AuditEventOut(
            id=e.id,
            occurred_at=e.occurred_at,
            actor_user_id=e.actor_user_id,
            actor_role=e.actor_role,
            actor_name=name,
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
            payload=e.payload,
            ip=e.ip,
        )
        for e, name in rows[:limit]
    ]
    next_before_id = items[-1].id if len(rows) > limit else None
    return AuditEventListOut(items=items, next_before_id=next_before_id)
