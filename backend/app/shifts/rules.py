"""Правила смены по времени. Чистые функции: всё, что зависит от «сейчас», получает его аргументом.

- Смена — календарная дата по Алматы. Время выхода раньше полудня относится к следующему дню:
  «00:30» смены 28 ноября = 29 ноября 00:30.
- Окно времени выхода: с shift_window_start (18:00) до shift_window_end (08:00 следующего утра).
- До 08:00 утра «сегодняшняя смена» — ещё вчерашняя (в 01:00 29-го идёт смена 28-го).
"""

from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from fastapi import status

from app.core.config import get_settings
from app.core.errors import DomainError
from app.identity.models import Role, User

ALMATY = ZoneInfo("Asia/Almaty")
NOON = time(12, 0)


class AnswerState(StrEnum):
    ON_TIME = "on_time"  # до 18:00
    LATE = "late"  # 18:00–21:00: можно, но «поздний ответ»
    CLOSED = "closed"  # после 21:00 — только админ компании


def parse_hhmm(value: str) -> time:
    try:
        hours, minutes = value.strip().split(":")
        return time(int(hours), int(minutes))
    except ValueError as exc:
        raise DomainError(
            "invalid_time",
            "Время в формате ЧЧ:ММ, например 01:30",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc


def at(shift_date: date, moment: time) -> datetime:
    """Момент смены в UTC: время до полудня — следующий календарный день."""
    day = shift_date + timedelta(days=1) if moment < NOON else shift_date
    return datetime.combine(day, moment, tzinfo=ALMATY).astimezone(UTC)


def current_shift(now: datetime) -> date:
    local = now.astimezone(ALMATY)
    end = parse_hhmm(get_settings().shift_window_end)
    return local.date() - timedelta(days=1) if local.time() < end else local.date()


def exit_at(shift_date: date, hhmm: str) -> datetime:
    moment = parse_hhmm(hhmm)
    s = get_settings()
    start, end = parse_hhmm(s.shift_window_start), parse_hhmm(s.shift_window_end)
    if not (moment >= start or moment <= end):
        raise DomainError(
            "exit_time_outside_shift",
            f"Время выхода — с {s.shift_window_start} до {s.shift_window_end} утра",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return at(shift_date, moment)


def answer_deadline(shift_date: date) -> datetime:
    return at(shift_date, parse_hhmm(get_settings().shift_answer_deadline))


def list_deadline(shift_date: date) -> datetime:
    return at(shift_date, parse_hhmm(get_settings().shift_list_deadline))


def shift_end(shift_date: date) -> datetime:
    return at(shift_date, parse_hhmm(get_settings().shift_window_end))


def answer_state(shift_date: date, now: datetime) -> AnswerState:
    if now < answer_deadline(shift_date):
        return AnswerState.ON_TIME
    if now < list_deadline(shift_date):
        return AnswerState.LATE
    return AnswerState.CLOSED


def deadline_passed(text: str) -> DomainError:
    return DomainError("deadline_passed", text, status_code=status.HTTP_409_CONFLICT)


def ensure_can_answer(user: User, shift_date: date, now: datetime) -> bool:
    """Можно ли ответить «нужна ли». Возвращает True, если ответ поздний."""
    state = answer_state(shift_date, now)
    if user.role == Role.COMPANY_ADMIN:
        return state != AnswerState.ON_TIME
    if state == AnswerState.CLOSED or now >= shift_end(shift_date):
        raise deadline_passed(
            "Срок ответа прошёл (21:00). Позвоните администратору HomeWay — он отметит за вас"
        )
    return state == AnswerState.LATE


def ensure_can_add(user: User, shift_date: date, now: datetime) -> bool:
    """Можно ли добавить человека. Возвращает True, если это поздняя запись (после 21:00)."""
    late = now >= list_deadline(shift_date)
    if user.role != Role.COMPANY_ADMIN and late:
        raise deadline_passed(
            "После 21:00 добавить человека может только администратор HomeWay — позвоните ему"
        )
    return late


def ensure_can_change(user: User, shift_date: date, now: datetime) -> None:
    """Снять человека / поменять время: админ заведения — до конца смены, компания — всегда."""
    if user.role != Role.COMPANY_ADMIN and now >= shift_end(shift_date):
        raise deadline_passed("Смена закончилась — изменения больше не нужны")


def quick_times() -> list[str]:
    return [t.strip() for t in get_settings().shift_quick_times.split(",") if t.strip()]
