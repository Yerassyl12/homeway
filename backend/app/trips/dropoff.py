"""Высадка без кнопки: по точкам GPS. Чистые функции.

Правила (решены 2026-11-30):
1. Машина ближе 80 м к дому человека.
2. Стоит: 15 с, если дом следующий по порядку; 40 с, если нет (светофор у чужого дома).
3. Уехала дальше 120 м → высажен, время = начало остановки.
   У последнего достаточно постоять 3 минуты.
Соседи ближе 30 м от ближайшего к остановке дома отмечаются той же остановкой.
Точки точностью хуже 50 м не учитываются.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

NEAR_M = 80
LEAVE_M = 120
NEIGHBOUR_M = 30
STILL_M = 25  # машина «стоит», пока не сдвинулась дальше этого от начала остановки
BAD_ACCURACY_M = 50
STOP_NEXT = timedelta(seconds=15)
STOP_OTHER = timedelta(seconds=40)
STOP_LAST = timedelta(minutes=3)


@dataclass(frozen=True)
class Fix:
    at: datetime
    lat: float
    lon: float
    accuracy_m: float | None = None


@dataclass(frozen=True)
class Home:
    key: str
    lat: float
    lon: float


def metres(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = 6_371_000
    d_lat, d_lon = radians(b_lat - a_lat), radians(b_lon - a_lon)
    h = sin(d_lat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(d_lon / 2) ** 2
    return 2 * r * asin(sqrt(h))


@dataclass(frozen=True)
class Stay:
    start: datetime
    end: datetime
    lat: float
    lon: float
    first: int  # номер первой точки остановки
    last: int


def stays(fixes: list[Fix]) -> list[Stay]:
    """Где машина стояла: подряд идущие точки в пределах 25 м от первой."""
    good = [f for f in sorted(fixes, key=lambda f: f.at) if (f.accuracy_m or 0) <= BAD_ACCURACY_M]
    out: list[Stay] = []
    i = 0
    while i < len(good):
        j = i
        while (
            j + 1 < len(good)
            and metres(good[i].lat, good[i].lon, good[j + 1].lat, good[j + 1].lon) <= STILL_M
        ):
            j += 1
        if j > i:
            lat = sum(f.lat for f in good[i : j + 1]) / (j - i + 1)
            lon = sum(f.lon for f in good[i : j + 1]) / (j - i + 1)
            out.append(Stay(good[i].at, good[j].at, lat, lon, i, j))
        i = j + 1
    return out


def dropped(fixes: list[Fix], homes: list[Home], done: set[str]) -> dict[str, datetime]:
    """Кто высажен и когда. homes — в порядке высадки по плану; done — уже отмечены раньше."""
    good = [f for f in sorted(fixes, key=lambda f: f.at) if (f.accuracy_m or 0) <= BAD_ACCURACY_M]
    left = [h for h in homes if h.key not in done]
    out: dict[str, datetime] = {}
    for stay in stays(fixes):
        if not left:
            break
        near = sorted(
            (metres(stay.lat, stay.lon, h.lat, h.lon), i, h)
            for i, h in enumerate(left)
            if metres(stay.lat, stay.lon, h.lat, h.lon) <= NEAR_M
        )
        if not near:
            continue
        _, index, home = near[0]
        need = STOP_NEXT if index == 0 else STOP_OTHER
        if stay.end - stay.start < need:
            continue
        after = good[stay.last + 1 :]
        went = any(metres(f.lat, f.lon, home.lat, home.lon) > LEAVE_M for f in after)
        is_last = len(left) == 1 or all(
            metres(home.lat, home.lon, h.lat, h.lon) <= NEIGHBOUR_M for h in left
        )
        if not went and not (is_last and stay.end - stay.start >= STOP_LAST):
            continue
        group = [h for h in left if metres(home.lat, home.lon, h.lat, h.lon) <= NEIGHBOUR_M]
        for h in group:
            out[h.key] = stay.start
        left = [h for h in left if h not in group]
    return out
