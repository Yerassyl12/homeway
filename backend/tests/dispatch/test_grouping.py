import itertools
import random

import pytest

from app.dispatch.engine.grouping import build_groups
from app.dispatch.engine.model import Person, Rules, Travel
from app.dispatch.engine.ordering import best_order, cycle, make_trip
from tests.dispatch.world import MIN, World, night, person


@pytest.mark.parametrize("seed", range(30))
def test_order_is_the_true_optimum(seed: int) -> None:
    rnd = random.Random(seed)
    w = World()
    w.add("v", 0, 0)
    keys = [
        w.add(f"p{i}", rnd.uniform(-9, 9), rnd.uniform(-9, 9)) for i in range(rnd.randint(1, 6))
    ]
    t = w.travel()

    def cost(order: tuple[str, ...]) -> int:
        return sum(t.get(a, b)[0] for a, b in itertools.pairwise(("v", *order)))  # type: ignore[index]

    found = best_order("v", keys, t)

    assert found is not None
    assert found[1] == cost(found[0]) == min(cost(o) for o in itertools.permutations(keys))


def test_trip_times() -> None:
    w = World()
    w.add("v", 0, 0)
    people = [person(w, "a", "v", 10, 0, 300), person(w, "b", "v", 15, 0, 310)]

    trip = make_trip("t", "v", people, w.travel(), Rules())

    assert trip is not None and trip.people == ("a", "b")
    assert trip.arrive_s == 305 * MIN  # за 5 минут до общего времени сбора
    assert trip.ready_s == 310 * MIN  # время сбора одно на всех
    assert trip.drop_s == (326 * MIN, 332 * MIN)  # +5 посадка, +10 путь, +1 высадка; +5, +1


@pytest.mark.parametrize("seed", range(10))
def test_invariants_on_random_nights(seed: int) -> None:
    w, people, _ = night(6, 12, 0, seed)
    by_key = {p.key: p for p in people}

    g = build_groups(people, w.travel())

    assert sorted(str(k) for t in g.trips for k in t.people) == sorted(str(p.key) for p in people)
    travel = w.travel()
    for trip in g.trips:
        assert len(trip.people) == 1 or cycle(trip, travel) <= 3600
        members = [by_key[k] for k in trip.people]
        assert {m.venue for m in members} == {trip.venue}
        assert len(members) <= 4
        exits = [m.exit_s for m in members]
        assert max(exits) - min(exits) <= 20 * MIN


def test_same_direction_together_opposite_apart() -> None:
    w = World()
    w.add("v", 0, 0)
    east = [person(w, f"e{i}", "v", 14 + i, i) for i in range(4)]
    west = [person(w, f"w{i}", "v", -14 - i, i) for i in range(4)]

    g = build_groups(east + west, w.travel())

    assert {frozenset(str(k)[0] for k in t.people) for t in g.trips} == {
        frozenset("e"),
        frozenset("w"),
    }
    assert len(g.trips) == 2


def test_nine_people_make_three_cars_or_two_with_a_big_one() -> None:
    w = World()
    w.add("v", 0, 0)
    people = [person(w, f"p{i}", "v", 8 + i, i % 3) for i in range(9)]
    t = w.travel()

    assert len(build_groups(people, t).trips) == 3
    big = build_groups(people, t, big_trips=2)
    assert len(big.trips) == 2 and max(len(x.people) for x in big.trips) <= 6


def test_time_window_is_respected() -> None:
    w = World()
    w.add("v", 0, 0)
    people = [person(w, "a", "v", 10, 0, 300), person(w, "b", "v", 10, 1, 321)]

    assert len(build_groups(people, w.travel()).trips) == 2


def test_unreachable_home_is_reported_not_lost() -> None:
    w = World()
    w.add("v", 0, 0)
    ok = person(w, "a", "v", 5, 0)
    travel = w.travel()

    g = build_groups([ok, Person("gone", "v", 300 * MIN)], travel)

    assert g.unreachable == ["gone"] and [t.people for t in g.trips] == [("a",)]
    assert best_order("v", ["a"], Travel()) is None


@pytest.mark.parametrize(("distance", "cars"), [(23, 1), (24, 2)])
def test_one_hour_from_pickup_to_next_pickup(distance: int, cars: int) -> None:
    w = World()
    w.add("v", 0, 0)
    people = [person(w, "a", "v", distance, 0), person(w, "b", "v", distance + 1, 0)]
    t = w.travel()
    # 5 до сбора + 5 посадка + (d+1) + 2 высадки + (d+1) обратно = 2d + 14 ≤ 60. Разница во
    # времени выхода (14 минут) водителя не задерживает: сбор один на всех.
    people[1] = Person("b", "v", 300 * MIN + 14 * MIN)
    assert len(build_groups(people, t).trips) == cars


def test_lonely_far_address_is_still_driven() -> None:
    w = World()
    w.add("v", 0, 0)
    far = person(w, "far", "v", 50, 0)
    (trip,) = build_groups([far], w.travel()).trips
    assert cycle(trip, w.travel()) > 3600
