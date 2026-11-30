from datetime import UTC, datetime, timedelta

import pytest

from app.trips.state import is_finished, is_started
from app.trips.steps import Facts, StepError, back, check_driver, real_time

MEET = datetime(2030, 1, 1, 23, 10, tzinfo=UTC)
M = timedelta(minutes=1)


def facts(step: str | None, photo: bool = True) -> Facts:
    return Facts(step, MEET, photo, frozenset({"a", "b"}))


def code(f: Facts, kind: str, at: datetime = MEET, came: tuple[str, ...] = ()) -> str | None:
    try:
        check_driver(f, kind, at, came)
    except StepError as e:
        assert e.message
        return e.code
    return None


def test_order_of_steps() -> None:
    need = {"head": None, "arrive": "heading", "depart": "waiting", "finish": "driving"}
    for kind, right in need.items():
        for step in (None, "heading", "waiting", "driving", "done", "cancelled"):
            got = code(facts(step), kind, came=("a", "b"))
            assert got == (None if step == right else "wrong_step"), (kind, step)


@pytest.mark.parametrize(
    ("minutes", "came", "expected"),
    [
        (-5, ("a", "b"), None),  # вышли все — можно раньше
        (0, ("a",), "too_early"),
        (14, ("a",), "too_early"),
        (15, ("a",), None),  # сбор 23:10 → до 23:25
        (15, (), "nobody_marked"),
    ],
)
def test_depart_timer_counts_from_the_meeting_time(
    minutes: int, came: tuple[str, ...], expected: str | None
) -> None:
    assert code(facts("waiting"), "depart", MEET + minutes * M, came) == expected


def test_nobody_and_photo() -> None:
    f = facts("waiting")
    assert code(f, "nobody", MEET + 14 * M) == "too_early"
    assert code(f, "nobody", MEET + 15 * M) is None
    no = facts("waiting", photo=False)
    assert code(no, "depart", MEET, ("a", "b")) == "photo_required"
    assert code(no, "nobody", MEET + 20 * M) == "photo_required"


def test_wrong_phone_clock_is_corrected() -> None:
    now = MEET
    assert real_time(now - 3 * M, now, now) == now - 3 * M  # нажал 3 минуты назад, был без связи
    ahead = timedelta(hours=1)  # часы спешат на час
    assert real_time(now + ahead - 3 * M, now + ahead, now) == now - 3 * M
    assert real_time(now - ahead - 3 * M, now - ahead, now) == now - 3 * M
    assert real_time(now + 30 * M, now, now) == now  # «из будущего» таймер не обмануть


def test_back_and_state() -> None:
    assert [back(s) for s in (None, "heading", "waiting", "driving", "done", "cancelled")] == [
        None,
        None,
        "heading",
        "waiting",
        "driving",
        "waiting",
    ]
    assert is_started("heading", False) and is_started(None, True) and not is_started(None, False)
    assert is_finished("done", False) and is_finished("cancelled", False)
    assert is_finished(None, True) and not is_finished("driving", True)
