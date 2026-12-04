"""Выгрузка архива в Excel: «Рейсы», «Люди», «Итоги». Пишем потоком — месяц без нехватки памяти."""

import io
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Font

from app.archive.schemas import ArchiveTrip, Summary
from app.shifts.rules import ALMATY

STEP = {
    None: "не отмечен",
    "heading": "ехал на точку",
    "waiting": "ждал людей",
    "driving": "вёз",
    "done": "завершён",
    "cancelled": "никто не вышел",
}


def hhmm(moment: datetime | None) -> str:
    return moment.astimezone(ALMATY).strftime("%H:%M") if moment else ""


def day(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def safe(text: str | None) -> str:
    """Имя «=СУММ(…)» не должно стать формулой в Excel админа."""
    value = text or ""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@") else value


def build(items: list[ArchiveTrip], summary: Summary) -> bytes:
    book = Workbook(write_only=True)

    def sheet(title: str, head: list[str]):  # type: ignore[no-untyped-def]
        ws = book.create_sheet(title)
        cells = []
        for name in head:
            from openpyxl.cell import WriteOnlyCell

            cell = WriteOnlyCell(ws, value=name)
            cell.font = Font(bold=True)
            cells.append(cell)
        ws.append(cells)
        return ws

    ws = sheet(
        "Рейсы",
        [
            "Дата",
            "Заведение",
            "Рейс",
            "Водитель",
            "Машина",
            "Сбор",
            "Выехал",
            "На месте",
            "Поехал",
            "Завершил",
            "Итог",
            "Людей по плану",
            "Вышло",
            "Км (план)",
            "Кто завершил",
        ],
    )
    for t in reversed(items):
        came = sum(p.came is True for p in t.people)
        ws.append(
            [
                day(t.shift_date),
                safe(t.venue_name),
                safe(t.label),
                safe(t.driver_name),
                safe(t.car),
                hhmm(t.meeting_at),
                hhmm(t.heading_at),
                hhmm(t.arrived_at),
                hhmm(t.departed_at),
                hhmm(t.finished_at),
                STEP.get(t.step, t.step),
                len(t.people),
                came,
                round((t.distance_m or 0) / 1000, 1),
                round(t.track_m / 1000, 1) if t.track_m is not None else "",
                "админ" if t.by_admin else ("водитель" if t.step else ""),
            ]
        )
    ws = sheet("Люди", ["Дата", "Сотрудник", "Заведение", "Рейс", "Водитель", "Вышел"])
    for t in reversed(items):
        for p in t.people:
            answer = {True: "да", False: "нет", None: "не отмечен"}[p.came]
            ws.append(
                [
                    day(t.shift_date),
                    safe(p.full_name),
                    safe(t.venue_name),
                    safe(t.label),
                    safe(t.driver_name),
                    answer,
                ]
            )
    head = ["", "Рейсов", "Завершено", "Никто не вышел", "Не отмечено", "Людей", "Вышло", "Км"]
    ws = sheet("Итоги", head)

    def row(name: str, x: object) -> list[object]:
        return [
            safe(name),
            *(getattr(x, k) for k in ("trips", "done", "cancelled", "not_marked")),
            *(getattr(x, k) for k in ("people_planned", "people_came", "distance_km")),
        ]

    ws.append(row("Всего", summary.total))
    ws.append([])
    ws.append(["Водители"])
    for d in summary.drivers:
        ws.append(row(d.full_name, d))
    ws.append([])
    ws.append(["Заведения"])
    for v in summary.venues:
        ws.append(row(v.name, v))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
