from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.security import generate_temp_password, hash_password
from app.identity.models import Role, User
from app.identity.phone import normalize_phone


def _phone_taken() -> DomainError:
    return DomainError(
        "phone_taken",
        "Пользователь с таким номером уже существует",
        status_code=status.HTTP_409_CONFLICT,
    )


async def create_user(
    db: AsyncSession, *, phone: str, full_name: str, role: Role
) -> tuple[User, str]:
    """Создаёт пользователя с временным паролем. Пароль возвращается один раз."""
    normalized = normalize_phone(phone)
    name = full_name.strip()
    if not name:
        raise DomainError("full_name_required", "Укажите имя")

    if await db.scalar(select(User.id).where(User.phone == normalized)) is not None:
        raise _phone_taken()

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
        raise _phone_taken() from exc
    await db.refresh(user)
    return user, temp_password
