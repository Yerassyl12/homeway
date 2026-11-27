"""Access-токены (JWT, 15 минут) и refresh-токены (случайная строка, 30 дней, ротация)."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

import jwt
from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.config import get_settings
from app.core.errors import DomainError
from app.identity.models import RefreshToken, User

JWT_ALGORITHM = "HS256"


def unauthorized(message: str = "Требуется вход") -> DomainError:
    return DomainError("unauthorized", message, status_code=status.HTTP_401_UNAUTHORIZED)


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    session_id: uuid.UUID


def create_access_token(user: User, session_id: uuid.UUID) -> str:
    settings = get_settings()
    expires = clock.utcnow() + timedelta(minutes=settings.access_token_ttl_minutes)
    claims = {
        "sub": str(user.id),
        "role": user.role,
        "sid": str(session_id),
        "type": "access",
        "exp": expires,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> AccessClaims:
    try:
        data = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "sid"]},
        )
        if data.get("type") != "access":
            raise unauthorized()
        return AccessClaims(user_id=uuid.UUID(data["sub"]), session_id=uuid.UUID(data["sid"]))
    except (jwt.PyJWTError, ValueError) as exc:
        raise unauthorized() from exc


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


async def issue_tokens(db: AsyncSession, user: User, *, device: str | None) -> IssuedTokens:
    now = clock.utcnow()
    raw = secrets.token_urlsafe(48)
    session = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        created_at=now,
        expires_at=now + timedelta(days=get_settings().refresh_token_ttl_days),
        device=device,
    )
    db.add(session)
    await db.flush()
    return IssuedTokens(create_access_token(user, session.id), raw, session.id)


async def find_refresh_token(db: AsyncSession, raw: str) -> RefreshToken | None:
    return await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw))
    )


async def revoke_all_sessions(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    reason: str,
    except_session: uuid.UUID | None = None,
) -> None:
    stmt = (
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=clock.utcnow(), revoked_reason=reason)
        .execution_options(synchronize_session="fetch")
    )
    if except_session is not None:
        stmt = stmt.where(RefreshToken.id != except_session)
    await db.execute(stmt)
