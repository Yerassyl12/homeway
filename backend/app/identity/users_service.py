"""Управление пользователями админом компании."""

import re
import uuid
from typing import Any

from fastapi import status
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.errors import DomainError
from app.core.security import generate_temp_password, hash_password
from app.identity.models import Role, User
from app.identity.phone import normalize_phone
from app.identity.service import create_user, phone_taken
from app.identity.tokens import revoke_all_sessions


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_condition(q: str) -> ColumnElement[bool]:
    q = q.strip()
    condition: ColumnElement[bool] = User.full_name.ilike(f"%{_escape_like(q)}%", escape="\\")
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 3:
        if len(digits) == 11 and digits[0] == "8":
            digits = "7" + digits[1:]
        condition = or_(condition, User.phone.like(f"%{digits}%"))
    return condition


async def list_users(
    db: AsyncSession,
    *,
    role: Role | None,
    active: bool | None,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[User], int]:
    conditions: list[ColumnElement[bool]] = []
    if role is not None:
        conditions.append(User.role == role)
    if active is not None:
        conditions.append(User.is_active.is_(active))
    if q and q.strip():
        conditions.append(_search_condition(q))

    total = await db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    rows = await db.scalars(
        select(User)
        .where(*conditions)
        .order_by(User.full_name, User.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


async def get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id, populate_existing=True)
    if user is None:
        raise DomainError(
            "user_not_found", "Пользователь не найден", status_code=status.HTTP_404_NOT_FOUND
        )
    return user


def _ensure_not_self(actor: User, user_id: uuid.UUID) -> None:
    if actor.id == user_id:
        raise DomainError("cannot_modify_self", "Это действие нельзя применить к самому себе")


async def admin_create_user(
    db: AsyncSession, *, actor: User, phone: str, full_name: str, role: Role, ip: str
) -> tuple[User, str]:
    user, temp_password = await create_user(db, phone=phone, full_name=full_name, role=role)
    await record_event(
        db,
        actor=actor,
        action="user.created",
        entity_type="user",
        entity_id=str(user.id),
        payload={"phone": user.phone, "full_name": user.full_name, "role": user.role},
        ip=ip,
    )
    await db.commit()
    return user, temp_password


async def update_user(
    db: AsyncSession,
    *,
    actor: User,
    user_id: uuid.UUID,
    full_name: str | None,
    phone: str | None,
    ip: str,
) -> User:
    user = await get_user_or_404(db, user_id)
    changes: dict[str, Any] = {}

    if full_name is not None:
        name = full_name.strip()
        if not name:
            raise DomainError("full_name_required", "Укажите имя")
        if name != user.full_name:
            changes["full_name"] = [user.full_name, name]
            user.full_name = name

    if phone is not None:
        normalized = normalize_phone(phone)
        if normalized != user.phone:
            taken = await db.scalar(
                select(User.id).where(User.phone == normalized, User.id != user.id)
            )
            if taken is not None:
                raise phone_taken()
            changes["phone"] = [user.phone, normalized]
            user.phone = normalized

    if changes:
        await record_event(
            db,
            actor=actor,
            action="user.updated",
            entity_type="user",
            entity_id=str(user.id),
            payload={"changes": changes},
            ip=ip,
        )
        await db.commit()
        await db.refresh(user)
    return user


async def reset_password(db: AsyncSession, *, actor: User, user_id: uuid.UUID, ip: str) -> str:
    _ensure_not_self(actor, user_id)
    user = await get_user_or_404(db, user_id)
    temp_password = generate_temp_password()
    user.password_hash = hash_password(temp_password)
    user.must_change_password = True
    await revoke_all_sessions(db, user_id=user.id, reason="password_reset")
    await record_event(
        db,
        actor=actor,
        action="user.password_reset",
        entity_type="user",
        entity_id=str(user.id),
        ip=ip,
    )
    await db.commit()
    return temp_password


async def set_active(
    db: AsyncSession, *, actor: User, user_id: uuid.UUID, active: bool, ip: str
) -> User:
    _ensure_not_self(actor, user_id)
    user = await get_user_or_404(db, user_id)
    if user.is_active != active:
        user.is_active = active
        if not active:
            await revoke_all_sessions(db, user_id=user.id, reason="deactivated")
        await record_event(
            db,
            actor=actor,
            action="user.activated" if active else "user.deactivated",
            entity_type="user",
            entity_id=str(user.id),
            ip=ip,
        )
        await db.commit()
        await db.refresh(user)
    return user
