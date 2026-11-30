"""Сборка плана: быстрая проверка на FakeProvider и полная ночь на живом Valhalla (-m valhalla)."""

import random
import time
from itertools import pairwise
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.dispatch.builder import FinalPlan, build_final
from app.dispatch.engine.assign import empty_drive, greedy, shortage, violations
from app.dispatch.engine.model import Driver, Person, Rules
from app.dispatch.engine.ordering import cycle
from app.geo.schemas import Point
from app.routing.fake import FakeProvider
from app.routing.valhalla import ValhallaProvider


def city(
    venues: int, per_venue: int, drivers: int
) -> tuple[dict[Any, Point], list[Person], list[Driver]]:
    rnd = random.Random(11)

    def near(spread: float) -> Point:
        return Point(lat=rnd.gauss(43.24, spread), lon=rnd.gauss(76.91, spread * 1.5))

    points: dict[Any, Point] = {}
    people = []
    for v in range(venues):
        points[f"v{v}"] = near(0.015)
        for i in range(per_venue):
            key = f"v{v}p{i}"
            points[key] = near(0.03)
            people.append(Person(key, f"v{v}", rnd.choice([300, 330, 360, 390, 420, 480]) * 60))
    fleet = []
    for d in range(drivers):
        points[f"d{d}"] = near(0.03)
        fleet.append(Driver(f"d{d}", 6 if d % 6 == 0 else 4))
    return points, people, fleet


def report(plan: FinalPlan, drivers: list[Driver], seconds: float) -> None:
    trips, a = plan.grouping.trips, plan.assignment
    assert violations(a, drivers, plan.travel, Rules()) == []
    base = greedy(trips, drivers, plan.travel, Rules())

    def km(x: Any) -> float:
        return sum(empty_drive(d, x.routes[d.key], plan.travel)[1] for d in drivers) / 1000

    rules = Rules()
    far = [t for t in trips if cycle(t, plan.travel) > rules.cycle_s]
    assert all(len(t.people) == 1 for t in far)  # дольше часа — только одиночные дальние адреса
    pairs = [p for r in a.routes.values() for p in pairwise(r)]
    tight = sum(shortage(x, y, plan.travel, rules) > 0 for x, y in pairs)
    used = sum(bool(r) for r in a.routes.values())
    print(
        f"\n{len(drivers)} водителей: {seconds:.0f} с, рейсов {len(trips)}, заняты {used}, "
        f"без водителя {len(a.uncovered)} (простое {len(base.uncovered)}), "
        f"пустых км {km(a):.0f} (простое {km(base):.0f}), "
        f"дольше часа {len(far)}, впритык {tight} из {len(pairs)} пар, "
        f"нет дороги {len(plan.grouping.unreachable)}"
    )


async def test_small_night_on_fake_roads() -> None:
    points, people, drivers = city(5, 8, 12)
    plan = await build_final(FakeProvider(), points, people, drivers, time_limit_s=1)
    assert sum(len(t.people) for t in plan.grouping.trips) == len(people)
    report(plan, drivers, 0)


@pytest.mark.valhalla
@pytest.mark.parametrize("drivers_n", [170, 50])
async def test_full_night_on_real_roads(drivers_n: int) -> None:
    points, people, drivers = city(40, 10, drivers_n)
    async with httpx.AsyncClient(timeout=120) as http:
        routing = ValhallaProvider(http, base_url=get_settings().routing_url, duration_factor=1.1)
        started = time.perf_counter()
        plan = await build_final(routing, points, people, drivers)
        seconds = time.perf_counter() - started
    report(plan, drivers, seconds)
    assert seconds < 60
