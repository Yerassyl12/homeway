import random
from itertools import pairwise

import pytest

from app.dispatch.engine.assign import fits, greedy, may_drive
from app.dispatch.engine.grouping import build_groups
from app.dispatch.engine.model import Driver, Person, Rules, Trip
from app.dispatch.engine.ordering import cycle, make_trip
from app.dispatch.engine.repair import Option, Repair
from tests.dispatch.world import MIN, World, night, person

R = Rules()


def check(r: Repair, o: Option) -> None:
    """Жёсткие правила варианта, независимо от алгоритма."""
    trips = [t for route in o.routes.values() for t in route] + o.uncovered
    onboard = [k for t in trips for k in t.people]
    assert sorted(map(str, onboard)) == sorted(map(str, r.people)), "людей потеряли или задвоили"
    old = {t.key: (d, t) for d, route in r.routes.items() for t in route}
    for d, route in o.routes.items():
        for t in route:
            if r.started(t):
                assert old[t.key][0] == d, "начавшийся рейс сменил водителя"
                continue
            assert may_drive(r.drivers[d], t)
            exits = [r.people[k].exit_s for k in t.people]
            assert max(exits) - min(exits) <= R.window_s
            assert t.arrive_s == max(exits) - R.arrive_before_s
            assert {r.people[k].venue for k in t.people} == {t.venue}
            assert len(t.people) == 1 or cycle(t, r.travel) <= R.cycle_s
        for a, b in pairwise(route):
            if not r.started(b):
                assert fits(a, b, r.travel, R)
        limit = r.drivers[d].fixed_trips if d in r.drivers else None
        assert limit is None or len(route) <= limit


def one_venue() -> tuple[World, dict[str, Person], dict[str, list[Trip]]]:
    """Ержан: 300, 360, 420, 480; Самат: 310, 370, 430. Один человек на рейс, 5 минут до дома."""
    w = World()
    for k, x in [("A", 0), ("B", 2), ("erzhan", 1), ("samat", 1)]:
        w.add(k, x, 0)
    people, routes = {}, {"erzhan": [], "samat": []}  # type: ignore[var-annotated]
    for d, times in [("erzhan", (300, 360, 420, 480)), ("samat", (310, 370, 430))]:
        for m in times:
            venue = "A" if d == "erzhan" else "B"
            p = person(w, f"{d}{m}", venue, 5, 0, m)
            people[p.key] = p
    t = w.travel()
    for p in people.values():
        trip = make_trip(f"{p.venue}{p.exit_s // MIN}", p.venue, [p], t, R)
        assert trip
        routes["erzhan" if p.venue == "A" else "samat"].append(trip)
    return w, people, routes  # type: ignore[return-value]


def repair(w, people, routes, now=0, **kw) -> Repair:  # type: ignore[no-untyped-def]
    drivers = {k: Driver(k, 4) for k in routes}
    return Repair(routes, [], people, drivers, now * MIN, w.travel(), **kw)


def test_nothing_changed_gives_the_same_plan() -> None:
    w, people, routes = one_venue()
    (o,) = repair(w, people, routes).options()
    assert o.routes == routes and o.notes == [] and o.uncovered == []


def test_lost_trip_is_compensated_from_the_busiest_driver() -> None:
    w, people, routes = one_venue()
    del people["samat430"]
    r = repair(w, people, routes)
    best, minimal = r.options()
    check(r, best), check(r, minimal)
    assert [len(minimal.routes[k]) for k in ("erzhan", "samat")] == [4, 2]
    assert [len(best.routes[k]) for k in ("erzhan", "samat")] == [3, 3]
    assert any("samat (2 → 3)" in n and "erzhan (4 → 3)" in n for n in best.notes)


def test_started_trips_never_move() -> None:
    w, people, routes = one_venue()
    del people["samat430"]
    r = repair(w, people, routes, now=476)  # у Ержана идёт последний рейс
    (o,) = r.options()
    check(r, o)
    assert o.routes["erzhan"] == routes["erzhan"]


def test_nobody_came_driver_gets_another_trip() -> None:
    w, people, routes = one_venue()
    del people["samat430"]
    r = repair(w, people, routes, now=440, released={"samat": "B"})
    best = r.options()[0]
    check(r, best)
    assert [t.key for t in best.routes["samat"]] == ["B310", "B370", "A480"]


def test_person_removed_or_moved_in_time() -> None:
    w = World()
    for k in ("A", "d"):
        w.add(k, 0, 0)
    a, b, c = (person(w, k, "A", 5 + i, 0, 300) for i, k in enumerate("abc"))
    t = w.travel()
    trip = make_trip("A#1", "A", [a, b, c], t, R)
    assert trip
    people = {"a": a, "c": Person("c", "A", 420 * MIN)}  # b сняли, c — на два часа позже
    r = Repair({"d": [trip]}, [], people, {"d": Driver("d", 4)}, 0, t)
    (o,) = r.options()
    check(r, o)
    assert [x.people for x in o.routes["d"]] == [("a",), ("c",)]


def test_new_person_takes_a_free_seat() -> None:
    w, people, routes = one_venue()
    people["new"] = person(w, "new", "A", 6, 0, 365)
    r = repair(w, people, routes)
    (o,) = r.options()
    check(r, o)
    assert {"erzhan360", "new"} in [set(t.people) for t in o.routes["erzhan"]]
    assert len(o.routes["erzhan"]) == 4


def test_absent_driver_hands_over_future_trips() -> None:
    w, people, routes = one_venue()
    r = repair(w, people, routes, now=306)  # A300 и B310 уже начались
    del r.drivers["samat"]
    o = r.options()[0]
    check_people = [k for route in o.routes.values() for t in route for k in t.people]
    assert [t.key for t in o.routes["samat"]] == ["B310"]
    assert len(check_people) + sum(len(t.people) for t in o.uncovered) == len(people)


@pytest.mark.parametrize("seed", range(40))
def test_random_changes_keep_every_hard_rule(seed: int) -> None:
    rnd = random.Random(seed)
    w, everyone, drivers = night(5, 8, 9, seed)
    drivers = [
        Driver(d.key, d.seats, fixed_trips=2 if i == 0 else None) for i, d in enumerate(drivers)
    ]
    for i in range(3):
        everyone.append(person(w, f"late{i}", "v0", rnd.uniform(-9, 9), 3, rnd.choice([330, 400])))
    t = w.travel()
    base = greedy(build_groups(everyone[:-3], t).trips, drivers, t, R)
    people = {p.key: p for p in everyone}
    for p in rnd.sample(everyone[:-3], 6):
        del people[p.key]
    for p in rnd.sample(sorted(people.values(), key=lambda p: str(p.key)), 3):
        people[p.key] = Person(p.key, p.venue, rnd.choice([310, 345, 450]) * MIN)
    now = rnd.choice([0, 320, 350]) * MIN
    # Людей в уже начавшихся рейсах заявка больше не двигает.
    for route in base.routes.values():
        for trip in route:
            for k in trip.people:
                if trip.arrive_s <= now and k in people:
                    people[k] = next(p for p in everyone if p.key == k)
    people = {
        k: p
        for k, p in people.items()
        if p.exit_s - R.arrive_before_s > now
        or any(k in x.people for route in base.routes.values() for x in route)
    }
    r = Repair(base.routes, base.uncovered, people, {d.key: d for d in drivers}, now, t)
    for o in r.options():
        check(r, o)


def test_trip_the_driver_has_already_pressed_stays_his() -> None:
    """Выехал раньше плана, потом отмечен «не работает» — начатый рейс у него не отбираем."""
    w, people, routes = one_venue()
    first = routes["samat"][0]
    for begun in (set(), {first.key}):
        r = repair(w, people, routes, now=0)
        r.begun = begun
        del r.drivers["samat"]
        kept = [t.key for t in r.minimal().routes.get("samat", [])]
        assert kept == ([first.key] if begun else [])
