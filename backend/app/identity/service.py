import uuid
from functools import lru_cache

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core import clock
from app.core.errors import DomainError
from app.core.security import generate_temp_password, hash_password, verify_password
from app.identity import rate_limit
from app.identity.models import Role, User
from app.identity.phone import InvalidPhoneError, normalize_phone
from app.identity.tokens import (
    IssuedTokens,
    find_refresh_token,
    issue_tokens,
    revoke_all_sessions,
    unauthorized,
)


def phone_taken() -> DomainError:
    return DomainError(
        "phone_taken",
        "Пользователь с таким номером уже существует",
        status_code=status.HTTP_409_CONFLICT,
    )


def invalid_credentials() -> DomainError:
    return DomainError(
        "invalid_credentials",
        "Неверный телефон или пароль",
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


@lru_cache
def _dummy_hash() -> str:
    # Проверяем пароль даже для несуществующего номера: время ответа не выдаёт, есть ли номер.
    return hash_password("dummy-password-for-timing")


async def create_user(
    db: AsyncSession, *, phone: str, full_name: str, role: Role
) -> tuple[User, str]:
    """Создаёт пользователя с временным паролем. Пароль возвращается один раз."""
    normalized = normalize_phone(phone)
    name = full_name.strip()
    if not name:
        raise DomainError("full_name_required", "Укажите имя")

    if await db.scalar(select(User.id).where(User.phone == normalized)) is not None:
        raise phone_taken()

    temp_password = generate_temp_password()
    user = User(
        phone=normalized,
        full_name=name,
        role=role,
        password_hash=hash_password(temp_password),
        must_change_password=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:  # гонка: тот же номер создали параллельно
        await db.rollback()
        raise phone_taken() from exc
    await db.refresh(user)
    return user, temp_password


async def login(
    db: AsyncSession, *, phone: str, password: str, ip: str, device: str | None
) -> tuple[User, IssuedTokens]:
    try:
        phone_key = normalize_phone(phone)
    except InvalidPhoneError:
        phone_key = phone.strip()[:32]

    await rate_limit.ensure_not_blocked(db, phone_key=phone_key, ip=ip)

    user = await db.scalar(select(User).where(User.phone == phone_key))
    password_ok = verify_password(password, user.password_hash if user else _dummy_hash())
    if user is None or not user.is_active or not password_ok:
        await rate_limit.register_failure(db, phone_key=phone_key, ip=ip)
        await record_event(
            db,
            actor=None,
            action="auth.login_failed",
            entity_type="user" if user else None,
            entity_id=str(user.id) if user else None,
            payload={"phone": phone_key},
            ip=ip,
        )
        await db.commit()  # попытка должна сохраниться, хотя дальше будет ошибка
        raise invalid_credentials()

    await rate_limit.reset(db, phone_key=phone_key, ip=ip)
    user.last_login_at = clock.utcnow()
    tokens = await issue_tokens(db, user, device=device)
    await record_event(
        db,
        actor=user,
        action="auth.login_succeeded",
        entity_type="user",
        entity_id=str(user.id),
        payload={"device": device} if device else None,
        ip=ip,
    )
    await db.commit()
    return user, tokens


async def refresh(db: AsyncSession, *, raw_token: str, ip: str) -> tuple[User, IssuedTokens]:
    session = await find_refresh_token(db, raw_token)
    if session is None:
        raise unauthorized()

    if session.revoked_at is not None:
        if session.revoked_reason != "rotated":
            raise unauthorized("Сессия завершена. Войдите снова")
        # Уже заменённый токен пришёл снова — похоже на кражу. Завершаем все сессии.
        await revoke_all_sessions(db, user_id=session.user_id, reason="reuse_detected")
        await record_event(
            db,
            actor=None,
            action="auth.refresh_reuse_detected",
            entity_type="user",
            entity_id=str(session.user_id),
            ip=ip,
        )
        await db.commit()
        raise unauthorized("Сессия завершена. Войдите снова")

    if session.expires_at <= clock.utcnow():
        raise unauthorized("Сессия истекла. Войдите снова")

    user = await db.get(User, session.user_id, populate_existing=True)
    if user is None or not user.is_active:
        raise unauthorized()

    session.revoked_at = clock.utcnow()
    session.revoked_reason = "rotated"
    tokens = await issue_tokens(db, user, device=session.device)
    await db.commit()
    return user, tokens


async def logout(db: AsyncSession, *, raw_token: str, ip: str) -> None:
    session = await find_refresh_token(db, raw_token)
    if session is None or session.revoked_at is not None:
        return
    session.revoked_at = clock.utcnow()
    session.revoked_reason = "logout"
    user = await db.get(User, session.user_id)
    await record_event(
        db,
        actor=user,
        action="auth.logout",
        entity_type="user",
        entity_id=str(session.user_id),
        ip=ip,
    )
    await db.commit()


async def change_password(
    db: AsyncSession,
    *,
    user: User,
    session_id: uuid.UUID,
    current_password: str,
    new_password: str,
    ip: str,
) -> User:
    if not verify_password(current_password, user.password_hash):
        raise DomainError("invalid_current_password", "Текущий пароль указан неверно")
    if current_password == new_password:
        raise DomainError("password_unchanged", "Новый пароль должен отличаться от текущего")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    await revoke_all_sessions(
        db, user_id=user.id, reason="password_changed", except_session=session_id
    )
    await record_event(
        db,
        actor=user,
        action="auth.password_changed",
        entity_type="user",
        entity_id=str(user.id),
        ip=ip,
    )
    await db.commit()
    await db.refresh(user)
    return user
