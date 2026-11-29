"""Правила смены по времени: границы сроков, полночь, окно времени выхода."""

from datetime import UTC, date, datetime

import pytest

from app.core.errors import DomainError
from app.identity.models import Role, User
from app.shifts import rules
from app.shifts.rules import AnswerState

SHIFT = date(2026, 11, 28)


def almaty(day: int, hh: int, mm: int = 0) -> datetime:
    """Момент по Алматы (UTC+5) → UTC."""
    return datetime(2026, 11, day, hh, mm, tzinfo=rules.ALMATY).astimezone(UTC)


def user(role: Role) -> User:
    return User(role=role, full_name="x", phone="+77000000000", password_hash="x")


@pytest.mark.parametrize(
    ("hhmm", "expected"),
    [
        ("22:00", almaty(28, 22)),
        ("23:30", almaty(28, 23, 30)),
        ("00:30", almaty(29, 0, 30)),  # после полуночи — та же смена, следующий день
        ("04:00", almaty(29, 4)),
        ("08:00", almaty(29, 8)),
        ("18:00", almaty(28, 18)),
    ],
)
def test_exit_time_after_midnight_belongs_to_same_shift(hhmm: str, expected: datetime) -> None:
    assert rules.exit_at(SHIFT, hhmm) == expected


@pytest.mark.parametrize("hhmm", ["17:59", "09:00", "12:00", "08:01"])
def test_exit_time_outside_window(hhmm: str) -> None:
    with pytest.raises(DomainError) as exc:
        rules.exit_at(SHIFT, hhmm)
    assert exc.value.code == "exit_time_outside_shift"


@pytest.mark.parametrize("bad", ["25:00", "abc", "1", "01:70"])
def test_invalid_time(bad: str) -> None:
    with pytest.raises(DomainError) as exc:
        rules.exit_at(SHIFT, bad)
    assert exc.value.code == "invalid_time"


@pytest.mark.parametrize(
    ("now", "state"),
    [
        (almaty(28, 17, 59), AnswerState.ON_TIME),
        (almaty(28, 18, 0), AnswerState.LATE),
        (almaty(28, 20, 59), AnswerState.LATE),
        (almaty(28, 21, 0), AnswerState.CLOSED),
    ],
)
def test_answer_deadlines(now: datetime, state: AnswerState) -> None:
    assert rules.answer_state(SHIFT, now) == state


def test_venue_admin_answer_rules() -> None:
    admin = user(Role.VENUE_ADMIN)
    assert rules.ensure_can_answer(admin, SHIFT, almaty(28, 17)) is False
    assert rules.ensure_can_answer(admin, SHIFT, almaty(28, 18, 30)) is True  # поздний
    with pytest.raises(DomainError) as exc:
        rules.ensure_can_answer(admin, SHIFT, almaty(28, 21, 1))
    assert exc.value.code == "deadline_passed" and exc.value.status_code == 409


def test_company_admin_has_no_deadlines() -> None:
    company = user(Role.COMPANY_ADMIN)
    assert rules.ensure_can_answer(company, SHIFT, almaty(28, 10)) is False
    assert rules.ensure_can_answer(company, SHIFT, almaty(29, 3)) is True
    assert rules.ensure_can_add(company, SHIFT, almaty(29, 2)) is True  # поздняя запись
    rules.ensure_can_change(company, SHIFT, almaty(30, 12))


def test_add_and_change_rules_for_venue_admin() -> None:
    admin = user(Role.VENUE_ADMIN)
    assert rules.ensure_can_add(admin, SHIFT, almaty(28, 20, 59)) is False
    with pytest.raises(DomainError):
        rules.ensure_can_add(admin, SHIFT, almaty(28, 21))
    rules.ensure_can_change(admin, SHIFT, almaty(29, 3))  # снять/поменять ночью — можно
    with pytest.raises(DomainError):
        rules.ensure_can_change(admin, SHIFT, almaty(29, 8))  # смена закончилась


@pytest.mark.parametrize(
    ("now", "shift"),
    [
        (almaty(28, 10), date(2026, 11, 28)),
        (almaty(28, 23), date(2026, 11, 28)),
        (almaty(29, 3), date(2026, 11, 28)),  # ночью — ещё смена 28-го
        (almaty(29, 8), date(2026, 11, 29)),
    ],
)
def test_current_shift(now: datetime, shift: date) -> None:
    assert rules.current_shift(now) == shift


def test_quick_times_from_settings() -> None:
    times = rules.quick_times()
    assert times[0] == "22:00" and times[-1] == "04:00" and len(times) == 13
