"""Серверные команды.

uv run python -m app.cli create-admin --phone "+7 701 000 00 00" --name "Админ HomeWay"
"""

import argparse
import asyncio
import sys

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.db import SessionLocal, engine
from app.core.errors import DomainError
from app.identity.models import Role
from app.identity.service import create_user


async def create_admin(db: AsyncSession, *, phone: str, name: str) -> str:
    """Создаёт админа компании и возвращает текст для вывода в консоль."""
    user, temp_password = await create_user(
        db, phone=phone, full_name=name, role=Role.COMPANY_ADMIN
    )
    await record_event(
        db,
        actor=None,
        action="user.created",
        entity_type="user",
        entity_id=str(user.id),
        payload={"phone": user.phone, "full_name": user.full_name, "role": user.role, "via": "cli"},
    )
    await db.commit()
    return (
        f"Админ компании создан: {user.full_name} ({user.phone})\n"
        f"Временный пароль: {temp_password}\n"
        "Пароль показывается один раз. При первом входе его нужно сменить."
    )


async def _run_create_admin(phone: str, name: str) -> int:
    try:
        async with SessionLocal() as db:
            print(await create_admin(db, phone=phone, name=name))
    except DomainError as exc:
        print(f"Ошибка: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Команды HomeWay")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-admin", help="создать админа компании")
    create.add_argument("--phone", required=True, help="номер телефона, например +77010000000")
    create.add_argument("--name", required=True, help="имя и фамилия")

    args = parser.parse_args(argv)
    if args.command == "create-admin":
        return asyncio.run(_run_create_admin(args.phone, args.name))
    return 2  # pragma: no cover - argparse не пропустит неизвестную команду


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
