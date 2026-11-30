"""Рейсы → водители (OR-Tools Routing).

Время каждого рейса известно заранее, поэтому «успевает» — это допустимость пары рейсов подряд:
конец i + дорога до заведения j + запас ≤ время на точке j. Жёстко: вовремя, места, закреплённые
заведения, не больше закреплённого числа рейсов, конец смены. Остальное — штрафы по важности.
"""

from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.dispatch.engine.model import Driver, Key, Rules, Travel, Trip

FAR = 10**7  # «нельзя»: больше любой длительности смены
UNKNOWN_HOME_S = 3600
# Штрафы. Единица — секунда пустого пробега.
P_FIXED = 20_000_000  # не добрали закреплённое число рейсов
P_DROP = 10_000_000  # рейс без водителя
P_IDLE = 100_000  # вышедший водитель без рейсов
P_PROMISED = 20_000  # за каждый рейс отклонения от обещанного в 18:00
P_EQUAL = 600  # за каждый рейс отклонения от среднего


@dataclass
class Assignment:
    routes: dict[Key, list[Trip]]
    uncovered: list[Trip] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def empty_drive(driver: Driver, route: list[Trip], travel: Travel) -> tuple[int, int]:
    """Пустой пробег водителя: дом → заведение, между рейсами, последняя высадка → дом."""
    if not route:
        return 0, 0
    hops = [(driver.key, route[0].venue)]
    hops += [(a.last, b.venue) for a, b in pairwise(route)]
    hops.append((route[-1].last, driver.key))
    # Пары без дороги (адрес дома надо поправить) в пробег не входят.
    legs = [leg for a, b in hops if (leg := travel.get(a, b)) is not None]
    return sum(s for s, _ in legs), sum(m for _, m in legs)


def fits(a: Trip, b: Trip, travel: Travel, rules: Rules) -> bool:
    drive = travel.get(a.last, b.venue)
    return drive is not None and a.end_s + drive[0] + rules.buffer_s <= b.arrive_s


def may_drive(driver: Driver, trip: Trip, shift_end_s: int) -> bool:
    return (
        len(trip.people) <= driver.seats
        and (not driver.venues or trip.venue in driver.venues)
        and trip.end_s <= shift_end_s
    )


def violations(
    plan: Assignment, drivers: list[Driver], travel: Travel, rules: Rules, shift_end_s: int
) -> list[str]:
    """Независимая от солвера проверка жёстких правил готового плана."""
    bad = []
    for d in drivers:
        route = plan.routes.get(d.key, [])
        bad += [
            f"{d.key}: рейс {t.key} ему нельзя" for t in route if not may_drive(d, t, shift_end_s)
        ]
        bad += [
            f"{d.key}: {a.key} → {b.key} не успевает"
            for a, b in pairwise(route)
            if not fits(a, b, travel, rules)
        ]
        if d.fixed_trips is not None and len(route) > d.fixed_trips:
            bad.append(f"{d.key}: рейсов больше закреплённого")
    seen = Counter(t.key for r in plan.routes.values() for t in r)
    bad += [f"рейс {k} у нескольких водителей" for k, n in seen.items() if n > 1]
    return bad


def _warnings(plan: Assignment, drivers: list[Driver], trips: list[Trip], travel: Travel) -> None:
    for d in drivers:
        if trips and all(travel.get(d.key, t.venue) is None for t in trips):
            plan.warnings.append(f"Водитель {d.key}: до дома нет дороги — поправьте адрес")
    for t in plan.uncovered:
        plan.warnings.append(f"Рейс {t.key} остался без водителя")
    for d in drivers:
        n = len(plan.routes[d.key])
        if d.fixed_trips is not None and n < d.fixed_trips:
            plan.warnings.append(f"Водитель {d.key}: закреплено {d.fixed_trips}, вышло {n}")
        elif d.promised is not None and n != d.promised:
            plan.warnings.append(f"Водитель {d.key}: обещано {d.promised}, вышло {n}")
        elif n == 0:
            plan.warnings.append(f"Водителю {d.key} не хватило рейса")


def greedy(
    trips: list[Trip], drivers: list[Driver], travel: Travel, rules: Rules, shift_end_s: int
) -> Assignment:
    """Простое распределение для сравнения: рейс — первому свободному водителю из списка."""
    plan = Assignment({d.key: [] for d in drivers})
    for t in sorted(trips, key=lambda t: t.arrive_s):
        for d in drivers:
            route = plan.routes[d.key]
            full = d.fixed_trips is not None and len(route) >= d.fixed_trips
            if full or not may_drive(d, t, shift_end_s):
                continue
            if not route or fits(route[-1], t, travel, rules):
                route.append(t)
                break
        else:
            plan.uncovered.append(t)
    return plan


def assign(
    trips: list[Trip],
    drivers: list[Driver],
    travel: Travel,
    rules: Rules | None = None,
    *,
    shift_end_s: int = 11 * 3600,  # 05:00, если смена начинается в 18:00
    time_limit_s: int = 20,
) -> Assignment:
    rules = rules or Rules()
    plan = Assignment({d.key: [] for d in drivers})
    if not trips or not drivers:
        plan.uncovered = list(trips)
        _warnings(plan, drivers, trips, travel)
        return plan

    n, m = len(trips), len(drivers)
    # Узлы: рейсы 0..n-1, старты водителей n..n+m-1 (дом), финиши n+m.. (дом).
    size = n + 2 * m
    cost = [[FAR] * size for _ in range(size)]
    gap = [[FAR] * size for _ in range(size)]
    for i, a in enumerate(trips):
        for j, b in enumerate(trips):
            if i != j and fits(a, b, travel, rules):
                cost[i][j] = (travel.get(a.last, b.venue) or (FAR, 0))[0]
                gap[i][j] = b.arrive_s - a.arrive_s
        for k, d in enumerate(drivers):
            out, back = travel.get(d.key, a.venue), travel.get(a.last, d.key)
            # Неточный адрес дома не лишает водителя рейсов — только удорожает их.
            cost[n + k][i] = out[0] if out else UNKNOWN_HOME_S
            cost[i][n + m + k] = back[0] if back else UNKNOWN_HOME_S
            gap[n + k][i] = 0
            gap[i][n + m + k] = 0
    for k in range(m):
        for e in range(m):
            cost[n + k][n + m + e] = gap[n + k][n + m + e] = 0

    starts = [n + k for k in range(m)]
    manager = pywrapcp.RoutingIndexManager(size, m, starts, [n + m + k for k in range(m)])
    routing: Any = pywrapcp.RoutingModel(manager)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(cost))

    # «Успевает»: недопустимая пара рейсов требует больше времени, чем длится горизонт.
    base = min(t.arrive_s for t in trips)
    horizon = max(t.arrive_s for t in trips) - base
    routing.AddDimension(routing.RegisterTransitMatrix(gap), horizon, horizon, False, "time")
    clock = routing.GetDimensionOrDie("time")
    ones = [1 if i < n else 0 for i in range(size)]
    routing.AddDimension(routing.RegisterUnaryTransitVector(ones), 0, n, True, "count")
    count = routing.GetDimensionOrDie("count")

    for i, t in enumerate(trips):
        index = manager.NodeToIndex(i)
        clock.CumulVar(index).SetValue(t.arrive_s - base)
        able = [k for k, d in enumerate(drivers) if may_drive(d, t, shift_end_s)]
        routing.VehicleVar(index).SetValues([-1, *able])
        routing.AddDisjunction([index], P_DROP)

    free = [d for d in drivers if d.fixed_trips is None]
    taken = sum(d.fixed_trips or 0 for d in drivers)
    average = max(0, n - taken) / len(free) if free else 0.0
    for k, d in enumerate(drivers):
        end = routing.End(k)
        routing.SetVehicleUsedWhenEmpty(True, k)
        if d.fixed_trips is not None:
            count.CumulVar(end).SetMax(d.fixed_trips)
            count.SetCumulVarSoftLowerBound(end, d.fixed_trips, P_FIXED)
        elif d.promised is not None:
            count.SetCumulVarSoftLowerBound(end, d.promised, P_PROMISED)
            count.SetCumulVarSoftUpperBound(end, d.promised, P_PROMISED)
        else:
            count.SetCumulVarSoftLowerBound(end, 1, P_IDLE)
            count.SetCumulVarSoftUpperBound(end, max(1, int(average)), P_EQUAL)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(time_limit_s)
    solution = routing.SolveWithParameters(params)
    if solution is None:  # рейсы необязательны, поэтому пустое решение есть всегда
        plan = greedy(trips, drivers, travel, rules, shift_end_s)
        _warnings(plan, drivers, trips, travel)
        return plan

    covered = set()
    for k, d in enumerate(drivers):
        index = solution.Value(routing.NextVar(routing.Start(k)))
        while not routing.IsEnd(index):
            node = manager.IndexToNode(index)
            covered.add(node)
            plan.routes[d.key].append(trips[node])
            index = solution.Value(routing.NextVar(index))
    plan.uncovered = [t for i, t in enumerate(trips) if i not in covered]
    _warnings(plan, drivers, trips, travel)
    return plan
