"""Лимит неудачных входов: не больше 5 за 15 минут на пару телефон + IP."""

import math
from datetime import timedelta

from fastapi import status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError
from app.identity.models import LoginAttempt

MAX_FAILED_ATTEMPTS = 5
WINDOW = timedelta(minutes=15)
RETENTION = timedelta(days=1)


async def ensure_not_blocked(db: AsyncSession, *, phone_key: str, ip: str) -> None:
    now = clock.utcnow()
    await db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < now - RETENTION))
    count, oldest = (
        await db.execute(
            select(func.count(), func.min(LoginAttempt.attempted_at)).where(
                LoginAttempt.phone_key == phone_key,
                LoginAttempt.ip == ip,
                LoginAttempt.attempted_at > now - WINDOW,
            )
        )
    ).one()
    if count >= MAX_FAILED_ATTEMPTS and oldest is not None:
        retry_after = max(1, math.ceil((oldest + WINDOW - now).total_seconds()))
        raise DomainError(
            "too_many_attempts",
            f"Слишком много попыток входа. Повторите через {math.ceil(retry_after / 60)} мин.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={"retry_after_seconds": retry_after},
        )


async def register_failure(db: AsyncSession, *, phone_key: str, ip: str) -> None:
    db.add(LoginAttempt(phone_key=phone_key, ip=ip, attempted_at=clock.utcnow()))
    await db.flush()


async def reset(db: AsyncSession, *, phone_key: str, ip: str) -> None:
    await db.execute(
        delete(LoginAttempt).where(LoginAttempt.phone_key == phone_key, LoginAttempt.ip == ip)
    )
