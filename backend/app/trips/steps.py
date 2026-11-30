"""Правила шагов рейса. Чистые функции.

Водителя ограничивают порядок шагов, таймер и фото. Админа компании — ничто.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

WAIT = timedelta(minutes=15)  # от времени сбора по расписанию
SKEW = timedelta(minutes=2)

ORDER = ("heading", "waiting", "driving", "done")
TARGET = {"head": "heading", "arrive": "waiting", "depart": "driving", "finish": "done"}
TIME = {
    "heading": "heading_at",
    "waiting": "arrived_at",
    "driving": "departed_at",
    "done": "finished_at",
}
ACTIVE = ("heading", "waiting", "driving")
OVER = ("done", "cancelled")


class StepError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def level(step: str | None) -> int:
    return ORDER.index(step) + 1 if step in ORDER else len(ORDER) if step == "cancelled" else 0


def real_time(phone_at: datetime, sent_at: datetime, now: datetime) -> datetime:
    """Когда нажали на самом деле: неверные часы телефона поправляем, будущего не бывает."""
    skew = now - sent_at
    at = phone_at + skew if abs(skew) > SKEW else phone_at
    return min(at, now)


@dataclass(frozen=True)
class Facts:
    step: str | None
    meeting_at: datetime
    has_photo: bool
    people: frozenset[Any] = field(default_factory=frozenset)

    @property
    def wait_until(self) -> datetime:
        return self.meeting_at + WAIT


def check_driver(f: Facts, kind: str, at: datetime, came: Collection[Any]) -> None:
    """Можно ли водителю сделать этот шаг. Иначе StepError с понятной причиной."""
    expected = {
        "head": None,
        "arrive": "heading",
        "depart": "waiting",
        "nobody": "waiting",
        "finish": "driving",
    }[kind]
    if f.step != expected:
        raise StepError("wrong_step", "Этот шаг сейчас сделать нельзя — экран обновлён")
    if kind in ("depart", "nobody") and not f.has_photo:
        raise StepError("photo_required", "Сначала сделайте фото на точке")
    early = at < f.wait_until
    if kind == "depart":
        if not came:
            raise StepError("nobody_marked", "Отметьте, кто вышел")
        if early and set(f.people) - set(came):
            raise StepError("too_early", "Ещё не все вышли — подождите до конца таймера")
    if kind == "nobody" and early:
        raise StepError("too_early", "Таймер ещё идёт — подождите")


def back(step: str | None) -> str | None:
    """Предыдущий шаг (админ вернул назад)."""
    if step == "cancelled":
        return "waiting"
    n = level(step)
    return ORDER[n - 2] if n >= 2 else None
