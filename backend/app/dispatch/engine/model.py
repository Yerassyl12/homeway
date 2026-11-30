"""Входные и выходные типы алгоритма. Время — целые секунды от произвольного начала смены."""

from dataclasses import dataclass, field
from typing import Any

Key = Any  # любой хешируемый ключ: UUID из базы или строка в тестах


class Travel:
    """Время (с) и расстояние (м) между точками. Пары нет или не доехать — None."""

    def __init__(self) -> None:
        self.venues: list[Key] = []
        self._cells: dict[tuple[Key, Key], tuple[int, int]] = {}

    def put(self, a: Key, b: Key, seconds: int | None, meters: int | None) -> None:
        if seconds is not None and meters is not None:
            self._cells[a, b] = (seconds, meters)

    def get(self, a: Key, b: Key) -> tuple[int, int] | None:
        return (0, 0) if a == b else self._cells.get((a, b))

    def to_next(self, last: Key) -> int:
        """Сколько ехать от последней высадки до ближайшего заведения (следующей точки сбора)."""
        legs = [leg[0] for v in self.venues if (leg := self.get(last, v)) is not None]
        return min(legs, default=0)


@dataclass(frozen=True)
class Person:
    key: Key
    venue: Key
    exit_s: int


@dataclass(frozen=True)
class Driver:
    key: Key
    seats: int
    # Закрепление (жёстко): только эти заведения / ровно столько рейсов. Пусто и None — нет.
    venues: frozenset[Key] = frozenset()
    fixed_trips: int | None = None
    # Число рейсов, обещанное в 18:00 (мягко).
    promised: int | None = None


@dataclass(frozen=True)
class Rules:
    window_s: int = 20 * 60  # разброс времени выхода в одной машине
    arrive_before_s: int = 5 * 60
    boarding_s: int = 5 * 60
    drop_s: int = 60
    min_buffer_s: int = 5 * 60  # запас перед следующим рейсом — обязательный
    buffer_s: int = 15 * 60  # … и желательный (мягко)
    cycle_s: int = 60 * 60  # от прибытия на точку до прибытия на следующую
    small_car: int = 4
    big_car: int = 6


@dataclass(frozen=True)
class Trip:
    key: str
    venue: Key
    people: tuple[Key, ...]  # в порядке высадки
    ready_s: int  # время сбора: одно на всех, по последнему выходу
    arrive_s: int  # водитель на точке (за 5 минут до времени сбора)
    drop_s: tuple[int, ...]  # время каждой высадки
    distance_m: int

    @property
    def end_s(self) -> int:
        return self.drop_s[-1]

    @property
    def last(self) -> Key:
        return self.people[-1]


@dataclass
class Grouping:
    trips: list[Trip] = field(default_factory=list)
    unreachable: list[Key] = field(default_factory=list)  # до дома нет дороги — поправить адрес
