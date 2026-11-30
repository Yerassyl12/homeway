"""Порядок высадки: лучший из всех вариантов (не больше 6 точек), маршрут незамкнутый."""

from collections.abc import Iterable

from app.dispatch.engine.model import Key, Person, Rules, Travel, Trip


def best_order(
    venue: Key, people: Iterable[Key], travel: Travel
) -> tuple[tuple[Key, ...], int, int] | None:
    """(порядок, секунды в пути, метры) или None, если кого-то не довезти."""
    best: tuple[int, int, tuple[Key, ...]] | None = None

    def walk(at: Key, left: tuple[Key, ...], done: tuple[Key, ...], sec: int, met: int) -> None:
        nonlocal best
        if best is not None and sec > best[0]:
            return
        if not left:
            if best is None or (sec, met) < best[:2]:
                best = (sec, met, done)
            return
        for i, p in enumerate(left):
            step = travel.get(at, p)
            if step is not None:
                walk(p, left[:i] + left[i + 1 :], (*done, p), sec + step[0], met + step[1])

    walk(venue, tuple(people), (), 0, 0)
    return None if best is None else (best[2], best[0], best[1])


def cycle(trip: Trip, travel: Travel) -> int:
    """Час водителя: от прибытия на точку сбора до прибытия на следующую."""
    return trip.end_s - trip.arrive_s + travel.to_next(trip.last)


def make_trip(
    key: str, venue: Key, people: list[Person], travel: Travel, rules: Rules
) -> Trip | None:
    found = best_order(venue, [p.key for p in people], travel)
    if found is None:
        return None
    order, _, meters = found
    ready = max(p.exit_s for p in people)
    now, at = ready + rules.boarding_s, venue
    drops = []
    for p in order:
        step = travel.get(at, p)
        if step is None:  # pragma: no cover - порядок построен по этим же парам
            return None
        now += step[0] + rules.drop_s
        drops.append(now)
        at = p
    # У всех людей машины одно время сбора — ready.
    arrive = ready - rules.arrive_before_s
    return Trip(key, venue, order, ready, arrive, tuple(drops), meters)
