"""Серверные команды.

uv run python -m app.cli create-admin --phone "+7 701 000 00 00" --name "Админ HomeWay"
uv run python -m app.cli parse-location "https://go.2gis.com/6Vpix"
uv run python -m app.cli route 43.2389,76.8897 43.2205,76.9622   # время и км (с перекрытиями)
"""

import argparse
import asyncio
import sys

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_event
from app.core.db import SessionLocal, engine
from app.core.errors import DomainError
from app.geo.schemas import Point
from app.geo.service import HTTP_TIMEOUT_S, parse_location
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


async def _run_parse_location(text: str) -> int:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_S) as http:
        try:
            loc = await parse_location(text, http)
        except DomainError as exc:
            print(f"Ошибка: {exc.message}", file=sys.stderr)
            return 1
    note = " (примерно: в ссылке только центр карты)" if loc.approximate else ""
    print(f"{loc.lat:.6f}, {loc.lon:.6f}  источник: {loc.source}{note}")
    if loc.link:
        print(f"ссылка: {loc.link}")
    return 0


def parse_point(text: str) -> Point:
    lat, lon = (float(x) for x in text.replace(" ", "").split(","))
    return Point(lat=lat, lon=lon)


async def _run_route(points: list[Point]) -> int:
    from app.core.config import get_settings
    from app.routing.deps import routing_for

    try:
        async with (
            SessionLocal() as db,
            httpx.AsyncClient(timeout=get_settings().routing_timeout_s) as http,
        ):
            provider = await routing_for(db, http)
            route = await provider.route(points)
    except DomainError as exc:
        print(f"Ошибка: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(
        f"{route.duration_s / 60:.1f} мин, {route.distance_m / 1000:.2f} км "
        f"(учтено перекрытий: {len(provider.closures)})"
    )
    for i, leg in enumerate(route.legs, start=1):
        print(f"  отрезок {i}: {leg.duration_s / 60:.1f} мин, {leg.distance_m / 1000:.2f} км")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Команды HomeWay")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-admin", help="создать админа компании")
    create.add_argument("--phone", required=True, help="номер телефона, например +77010000000")
    create.add_argument("--name", required=True, help="имя и фамилия")

    parse = commands.add_parser("parse-location", help="разобрать ссылку 2GIS или координаты")
    parse.add_argument("text", help="ссылка «Поделиться» из 2GIS или «43.26, 76.92»")

    route = commands.add_parser("route", help="время и км по дорогам между точками")
    route.add_argument("points", nargs="+", type=parse_point, help="lat,lon (2–10 точек)")

    args = parser.parse_args(argv)
    if args.command == "create-admin":
        return asyncio.run(_run_create_admin(args.phone, args.name))
    if args.command == "parse-location":
        return asyncio.run(_run_parse_location(args.text))
    if args.command == "route":
        return asyncio.run(_run_route(args.points))
    return 2  # pragma: no cover - argparse не пропустит неизвестную команду


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
