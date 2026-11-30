"""Загрузка сотрудников из Excel.

Два шага: `preview` читает файл и ничего не пишет (строки с найденными точками и ошибками),
`commit` получает проверенные админом строки и добавляет всех одной транзакцией.
"""

import asyncio
import io
import uuid
import zipfile
from typing import Any

import httpx
from fastapi import status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.directory.employees_service import add_employee
from app.directory.models import Employee, Venue
from app.directory.schemas import (
    EmployeeIn,
    ImportPreviewOut,
    ImportResultOut,
    ImportRowIn,
    ImportRowOut,
    Location,
)
from app.geo.schemas import ParsedLocation, Point
from app.geo.service import ensure_in_service_area, parse_location
from app.identity.models import User
from app.identity.phone import normalize_phone

MAX_BYTES = 2 * 1024 * 1024
MAX_UNPACKED = 50 * 1024 * 1024  # xlsx — это zip: защита от «бомб»
MAX_ROWS = 1000
MAX_COLUMNS = 30
PARALLEL_LINKS = 4

COLUMNS = ("Заведение", "Имя", "Телефон", "Должность", "Адрес", "Подсказка")
REQUIRED = ("Заведение", "Имя", "Телефон", "Адрес")


def invalid_file(message: str) -> DomainError:
    return DomainError("invalid_file", message, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


def key(text: str) -> str:
    return " ".join(text.split()).casefold().replace("ё", "е")


def cell_text(value: Any) -> str:
    # Excel хранит телефон числом: 77015551234.0 → «77015551234».
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else str(value).strip()


def read_rows(data: bytes) -> list[tuple[int, dict[str, str]]]:
    """Непустые строки файла: (номер строки в Excel, значения по столбцам)."""
    if len(data) > MAX_BYTES:
        raise invalid_file("Файл больше 2 МБ")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
                raise invalid_file("Файл слишком большой")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        # Размер листа из файла может врать (пустые строки до миллиона) — не доверяем ему.
        sheet.reset_dimensions()
        return _rows(sheet.iter_rows(values_only=True, max_col=MAX_COLUMNS))
    except DomainError:
        raise
    except Exception as exc:  # openpyxl на битом файле бросает что угодно
        raise invalid_file("Это не файл Excel (.xlsx) или он повреждён") from exc


def _rows(source: Any) -> list[tuple[int, dict[str, str]]]:
    header: dict[str, int] = {}
    result: list[tuple[int, dict[str, str]]] = []
    for number, cells in enumerate(source, start=1):
        if number > MAX_ROWS * 5:
            raise invalid_file("В файле слишком много пустых строк. Удалите их")
        texts = [cell_text(c) for c in cells]
        if not any(texts):
            continue
        if not header:
            found = {key(t).rstrip(" *"): i for i, t in enumerate(texts) if t}
            header = {c: found[key(c)] for c in COLUMNS if key(c) in found}
            missing = [c for c in REQUIRED if c not in header]
            if missing:
                raise invalid_file(f"В первой строке нет столбцов: {', '.join(missing)}")
            continue
        if len(result) == MAX_ROWS:
            raise invalid_file(f"Больше {MAX_ROWS} строк. Разделите файл на части")
        values = {c: texts[i] if i < len(texts) else "" for c, i in header.items()}
        if any(values.values()):
            result.append((number, {c: values.get(c, "") for c in COLUMNS}))
    if not result:
        raise invalid_file("В файле нет сотрудников")
    return result


def template() -> bytes:
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Сотрудники"
    for column, (name, width) in enumerate(
        zip(COLUMNS, (28, 28, 20, 16, 48, 32), strict=True), start=1
    ):
        cell = sheet.cell(row=1, column=column, value=name + (" *" if name in REQUIRED else ""))
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = width
    for row in range(2, MAX_ROWS + 2):
        sheet.cell(row=row, column=3).number_format = "@"  # телефон — текст, «+» не пропадёт
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def _locations(
    texts: set[str], http: httpx.AsyncClient
) -> dict[str, ParsedLocation | DomainError]:
    gate = asyncio.Semaphore(PARALLEL_LINKS)

    async def one(text: str) -> tuple[str, ParsedLocation | DomainError]:
        async with gate:
            try:
                return text, await parse_location(text, http)
            except DomainError as exc:
                return text, exc

    return dict(await asyncio.gather(*(one(t) for t in texts)))


async def _existing(db: AsyncSession) -> dict[tuple[uuid.UUID, str], bool]:
    """(заведение, телефон) → активен ли хоть один такой сотрудник."""
    known: dict[tuple[uuid.UUID, str], bool] = {}
    for venue_id, phone, active in await db.execute(
        select(Employee.venue_id, Employee.phone, Employee.is_active)
    ):
        known[venue_id, phone] = known.get((venue_id, phone), False) or active
    return known


async def preview(db: AsyncSession, data: bytes, http: httpx.AsyncClient) -> ImportPreviewOut:
    rows = await asyncio.to_thread(read_rows, data)
    venues: dict[str, list[Venue]] = {}
    for v in await db.scalars(select(Venue)):
        venues.setdefault(key(v.name), []).append(v)
    known = await _existing(db)
    places = await _locations({v["Адрес"] for _, v in rows if v["Адрес"]}, http)

    seen: dict[tuple[uuid.UUID, str], int] = {}
    result: list[ImportRowOut] = []
    for number, values in rows:
        errors: list[str] = []
        warnings: list[str] = []
        matches = venues.get(key(values["Заведение"]), [])
        active = [v for v in matches if v.is_active]
        venue = active[0] if len(active) == 1 else None
        if not values["Заведение"]:
            errors.append("Не указано заведение")
        elif len(active) > 1:
            errors.append("Несколько заведений с таким названием. Переименуйте одно из них")
        elif venue is None:
            errors.append("Заведение отключено" if matches else "Такого заведения нет в системе")

        phone = ""
        try:
            phone = normalize_phone(values["Телефон"])
        except DomainError as exc:
            errors.append(exc.message)

        place = places.get(values["Адрес"])
        if place is None:
            errors.append("Нет адреса: нужна ссылка 2GIS или координаты")
        elif isinstance(place, DomainError):
            errors.append(place.message)
        elif place.approximate:
            warnings.append("В ссылке только центр карты: проверьте точку")

        if venue is not None and phone:
            pair = (venue.id, phone)
            if known.get(pair):
                errors.append("Такой сотрудник уже есть в заведении")
            elif pair in seen:
                errors.append(f"Повтор строки {seen[pair]}")
            else:
                if pair in known:
                    errors.append("Сотрудник есть среди убранных. Нажмите «Вернуть» в списке")
                seen[pair] = number

        employee = None
        if isinstance(place, ParsedLocation) and phone:
            try:
                employee = EmployeeIn(
                    full_name=values["Имя"],
                    phone=phone,
                    position=values["Должность"] or None,
                    home=Location(
                        point=Point(lat=place.lat, lon=place.lon),
                        source=place.source,
                        link=place.link,
                    ),
                    home_note=values["Подсказка"] or None,
                )
            except ValidationError:
                pass
        if not values["Имя"]:
            errors.append("Не указано имя")
        elif employee is None and not errors:
            errors.append("Слишком длинный текст в строке")
        result.append(
            ImportRowOut(
                row=number,
                venue_name=values["Заведение"][:200],
                full_name=values["Имя"][:200],
                phone=phone or values["Телефон"][:32],
                venue_id=venue.id if venue else None,
                employee=None if errors else employee,
                errors=errors,
                warnings=warnings,
            )
        )
    return ImportPreviewOut(rows=result, ready=sum(1 for r in result if not r.errors))


async def commit(
    db: AsyncSession, *, actor: User, rows: list[ImportRowIn], ip: str
) -> ImportResultOut:
    # Блокируем заведения: двойное нажатие не добавит сотрудников дважды.
    ids = sorted({r.venue_id for r in rows})
    venues = {
        v.id: v
        for v in await db.scalars(
            select(Venue).where(Venue.id.in_(ids)).order_by(Venue.id).with_for_update()
        )
    }
    known = set(await _existing(db))
    # Сначала проверяем всех, потом добавляем: либо все, либо никто.
    checked: list[tuple[Venue, EmployeeIn]] = []
    for row in rows:
        venue = venues.get(row.venue_id)
        pair = (row.venue_id, normalize_phone(row.employee.phone))
        if venue is None or not venue.is_active or pair in known:
            raise DomainError(
                "import_outdated",
                f"«{row.employee.full_name}»: данные изменились после проверки. "
                "Никто не добавлен, загрузите файл ещё раз",
                status_code=status.HTTP_409_CONFLICT,
            )
        known.add(pair)
        ensure_in_service_area(row.employee.home.point)
        checked.append((venue, row.employee))
    for venue, data in checked:
        await add_employee(db, actor=actor, venue=venue, data=data, ip=ip)
    await db.commit()
    return ImportResultOut(created=len(rows))
