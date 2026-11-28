"""Зависимости FastAPI: кто делает запрос и есть ли у него права."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import DomainError
from app.identity.models import Role, User
from app.identity.tokens import decode_access_token, unauthorized

DbSession = Annotated[AsyncSession, Depends(get_db)]

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    session_id: uuid.UUID


async def auth_allow_pending(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthContext:
    """Любой вошедший активный пользователь, даже с ещё не сменённым временным паролем.

    Пользователь загружается из БД на каждом запросе — деактивация действует мгновенно.
    """
    if credentials is None:
        raise unauthorized()
    claims = decode_access_token(credentials.credentials)
    user = await db.get(User, claims.user_id, populate_existing=True)
    if user is None or not user.is_active:
        raise unauthorized()
    return AuthContext(user=user, session_id=claims.session_id)


async def auth_context(
    ctx: Annotated[AuthContext, Depends(auth_allow_pending)],
) -> AuthContext:
    if ctx.user.must_change_password:
        raise DomainError(
            "password_change_required",
            "Сначала смените временный пароль",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return ctx


async def current_user(ctx: Annotated[AuthContext, Depends(auth_context)]) -> User:
    return ctx.user


def require_role(*roles: Role) -> Callable[..., Awaitable[User]]:
    async def dependency(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise DomainError(
                "forbidden", "Недостаточно прав", status_code=status.HTTP_403_FORBIDDEN
            )
        return user

    return dependency


CompanyAdmin = Annotated[User, Depends(require_role(Role.COMPANY_ADMIN))]
AnyAdmin = Annotated[User, Depends(require_role(Role.COMPANY_ADMIN, Role.VENUE_ADMIN))]
Driver = Annotated[User, Depends(require_role(Role.DRIVER))]
