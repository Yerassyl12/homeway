import re

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cli import create_admin, main
from app.core.errors import DomainError
from app.core.security import verify_password
from app.identity.models import Role, User


async def test_create_admin_creates_company_admin_and_shows_password_once(
    db: AsyncSession,
) -> None:
    output = await create_admin(db, phone="8 701 000 00 01", name="Админ HomeWay")

    user = (await db.execute(select(User).where(User.phone == "+77010000001"))).scalar_one()
    assert user.role == Role.COMPANY_ADMIN
    assert user.must_change_password is True

    match = re.search(r"Временный пароль: (\S+)", output)
    assert match is not None
    assert verify_password(match.group(1), user.password_hash)
    assert output.count(match.group(1)) == 1

    from app.audit.models import AuditEvent

    event = (
        await db.execute(select(AuditEvent).where(AuditEvent.entity_id == str(user.id)))
    ).scalar_one()
    assert event.action == "user.created"
    assert event.payload["via"] == "cli"


async def test_create_admin_with_taken_phone_fails(db: AsyncSession) -> None:
    await create_admin(db, phone="+77010000002", name="Первый")

    with pytest.raises(DomainError):
        await create_admin(db, phone="+77010000002", name="Второй")


def test_cli_requires_phone_and_name() -> None:
    with pytest.raises(SystemExit):
        main(["create-admin", "--phone", "+77010000003"])
