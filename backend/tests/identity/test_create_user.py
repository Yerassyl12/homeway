import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.security import verify_password
from app.identity.models import Role, User
from app.identity.service import create_user


async def test_create_user_normalizes_phone_and_requires_password_change(
    db: AsyncSession,
) -> None:
    user, temp_password = await create_user(
        db, phone="8 701 123 45 67", full_name="Айдар Водитель", role=Role.DRIVER
    )

    saved = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert saved.phone == "+77011234567"
    assert saved.full_name == "Айдар Водитель"
    assert saved.role == Role.DRIVER
    assert saved.must_change_password is True
    assert saved.is_active is True
    assert saved.created_at is not None
    assert saved.last_login_at is None
    assert verify_password(temp_password, saved.password_hash)


async def test_duplicate_phone_in_any_format_is_rejected(db: AsyncSession) -> None:
    await create_user(db, phone="+77011234567", full_name="Первый", role=Role.DRIVER)

    with pytest.raises(DomainError) as exc_info:
        await create_user(db, phone="8 (701) 123-45-67", full_name="Второй", role=Role.VENUE_ADMIN)

    assert exc_info.value.code == "phone_taken"
    assert exc_info.value.status_code == 409


async def test_full_name_is_trimmed_and_required(db: AsyncSession) -> None:
    user, _ = await create_user(
        db, phone="+77011234568", full_name="  Админ HomeWay  ", role=Role.COMPANY_ADMIN
    )
    assert user.full_name == "Админ HomeWay"

    with pytest.raises(DomainError) as exc_info:
        await create_user(db, phone="+77011234569", full_name="   ", role=Role.DRIVER)
    assert exc_info.value.code == "full_name_required"


async def test_role_check_constraint_exists_in_database(db: AsyncSession) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        await db.execute(
            text(
                "INSERT INTO users (phone, full_name, role, password_hash) "
                "VALUES ('+77019999999', 'X', 'superuser', 'h')"
            )
        )
