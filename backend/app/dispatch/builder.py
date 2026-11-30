"""Окончательный план: матрицы из routing + алгоритм. Без БД."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass

from app.dispatch.engine.assign import Assignment, assign
from app.dispatch.engine.grouping import build_groups
from app.dispatch.engine.model import Driver, Grouping, Key, Person, Rules, Travel
from app.geo.schemas import Point
from app.routing.provider import RoutingProvider

BIG_CAR_TRIPS = 2  # столько больших групп за смену рассчитываем на одну 7-местную машину


@dataclass
class FinalPlan:
    grouping: Grouping
    assignment: Assignment
    travel: Travel


async def load(
    routing: RoutingProvider,
    travel: Travel,
    points: dict[Key, Point],
    sources: list[Key],
    targets: list[Key],
) -> None:
    if not sources or not targets:
        return
    m = await routing.matrix([points[k] for k in sources], [points[k] for k in targets])
    for i, a in enumerate(sources):
        for j, b in enumerate(targets):
            travel.put(a, b, m.durations_s[i][j], m.distances_m[i][j])


async def build_final(
    routing: RoutingProvider,
    points: dict[Key, Point],
    people: list[Person],
    drivers: list[Driver],
    rules: Rules | None = None,
    *,
    time_limit_s: int = 20,
) -> FinalPlan:
    rules = rules or Rules()
    travel = Travel()
    homes: dict[Key, list[Key]] = defaultdict(list)
    for p in people:
        homes[p.venue].append(p.key)
    venues = list(homes)
    travel.venues = venues
    # «Час» рейса включает дорогу до следующей точки, поэтому дома → заведения нужны до группировки.
    await asyncio.gather(
        load(routing, travel, points, [p.key for p in people], venues),
        *(load(routing, travel, points, [v, *hs], hs) for v, hs in homes.items()),
    )

    big = BIG_CAR_TRIPS * sum(d.seats >= rules.big_car for d in drivers)
    # Расчёты — в потоке: сервер тем временем отвечает на запросы.
    grouping = await asyncio.to_thread(build_groups, people, travel, rules, big_trips=big)

    last = list({t.last for t in grouping.trips})
    driver_keys = [d.key for d in drivers]
    await asyncio.gather(
        load(routing, travel, points, driver_keys, venues),
        load(routing, travel, points, last, driver_keys),
    )
    assignment = await asyncio.to_thread(
        assign,
        grouping.trips,
        drivers,
        travel,
        rules,
        time_limit_s=time_limit_s,
    )
    return FinalPlan(grouping, assignment, travel)
