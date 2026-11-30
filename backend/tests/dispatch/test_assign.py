from dataclasses import replace

import pytest

from app.dispatch.engine.assign import assign, empty_drive, greedy, violations
from app.dispatch.engine.grouping import build_groups
from app.dispatch.engine.model import Driver, Rules, Travel, Trip
from tests.dispatch.world import MIN, World, night

RULES = Rules()


def trip(w: World, key: str, venue: str, start_min: int, people: int = 1) -> Trip:
    """Рейс: на точке в start_min, дом в 10 минутах от заведения, конец через 25 минут."""
    x, y = w.at[venue]
    keys = tuple(w.add(f"{key}_{i}", x + 10, y) for i in range(people))
    s = start_min * MIN
    return Trip(key, venue, keys, s + 5 * MIN, s, tuple([s + 25 * MIN] * people), 7000)


def solve(trips: list[Trip], drivers: list[Driver], w: World, seconds: int = 1):  # type: ignore[no-untyped-def]
    t = w.travel()
    plan = assign(trips, drivers, t, time_limit_s=seconds)
    assert violations(plan, drivers, t, RULES) == []
    return plan


def city() -> World:
    w = World()
    for key, x, y in [("A", 0, 0), ("B", 3, 0), ("d1", 1, 0), ("d2", 2, 0), ("d3", 50, 0)]:
        w.add(key, x, y)
    return w


def counts(plan) -> dict[str, int]:  # type: ignore[no-untyped-def]
    return {str(k): len(v) for k, v in plan.routes.items()}


def test_next_point_exactly_when_he_gets_there_but_never_late() -> None:
    # Конец в 325, обратно 10 минут → следующая точка с 335-й минуты.
    for start, covered in [(335, 2), (334, 1)]:
        w = city()
        trips = [trip(w, "t1", "A", 300), trip(w, "t2", "A", start)]
        plan = solve(trips, [Driver("d1", 4)], w)
        assert len(plan.routes["d1"]) == covered
        assert len(plan.uncovered) == 2 - covered
    assert any("без водителя" in x for x in plan.warnings)


def test_15_minutes_spare_is_preferred_when_possible() -> None:
    w = city()
    trips = [trip(w, "t1", "A", 300), trip(w, "t2", "A", 301), trip(w, "t3", "A", 336)]
    trips += [trip(w, "t4", "A", 352)]
    plan = solve(trips, [Driver("d1", 4), Driver("d2", 4)], w)
    assert plan.uncovered == []


def test_system_has_no_own_trip_cap() -> None:
    w = city()
    trips = [trip(w, f"t{i}", "A", 300 + 60 * i) for i in range(9)]
    assert counts(solve(trips, [Driver("d1", 4)], w)) == {"d1": 9}


def test_pinned_venues_and_exact_trip_count() -> None:
    w = city()
    trips = [trip(w, f"a{i}", "A", 300 + i * 60) for i in range(3)]
    trips += [trip(w, f"b{i}", "B", 300 + i * 60) for i in range(3)]
    d1 = Driver("d1", 4, venues=frozenset({"A"}), fixed_trips=2)

    plan = solve(trips, [d1, Driver("d2", 4), Driver("d3", 4)], w)

    assert [t.venue for t in plan.routes["d1"]] == ["A", "A"]
    assert plan.uncovered == []


def test_unreachable_pin_gives_warning_and_never_breaks_rules() -> None:
    w = city()
    d1 = Driver("d1", 4, venues=frozenset({"B"}), fixed_trips=2)
    plan = solve([trip(w, "t", "A", 300)], [d1], w)
    assert counts(plan) == {"d1": 0}
    assert "Водитель d1: закреплено 2, вышло 0" in plan.warnings


def test_every_driver_gets_a_trip_and_promises_are_kept() -> None:
    w = city()
    trips = [trip(w, f"t{i}", "A", 300 + i * 60) for i in range(5)]
    drivers = [Driver("d1", 4), Driver("d2", 4), Driver("d3", 4)]  # d3 живёт далеко
    assert min(counts(solve(trips, drivers, w)).values()) >= 1

    promised = [replace(d, promised=n) for d, n in zip(drivers, (1, 1, 3), strict=True)]
    assert counts(solve(trips, promised, w)) == {"d1": 1, "d2": 1, "d3": 3}


def test_seats_and_no_shift_end() -> None:
    w = city()
    big = trip(w, "big", "A", 300, people=6)
    morning = trip(w, "morning", "A", 720)  # 06:00
    plan = solve([big, morning], [Driver("d1", 4), Driver("d2", 6)], w)
    assert plan.routes["d2"][0].key == "big" and plan.uncovered == []


def test_nearest_driver_takes_the_trip() -> None:
    w = city()
    plan = solve([trip(w, "t", "A", 300)], [Driver("d3", 4), Driver("d1", 4)], w)
    assert counts(plan) == {"d3": 0, "d1": 1}


def test_empty_inputs() -> None:
    w = city()
    t = trip(w, "t", "A", 300)
    assert assign([t], [], Travel()).uncovered == [t]
    assert assign([], [Driver("d1", 4)], Travel()).warnings == ["Водителю d1 не хватило рейса"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_random_night_is_valid_and_better_than_greedy(seed: int) -> None:
    w, people, drivers = night(8, 10, 14, seed)
    t = w.travel()
    trips = build_groups(people, t).trips

    plan = assign(trips, drivers, t, time_limit_s=3)
    base = greedy(trips, drivers, t, RULES)

    def empty(p) -> int:  # type: ignore[no-untyped-def]
        return sum(empty_drive(d, p.routes[d.key], t)[1] for d in drivers)

    assert violations(plan, drivers, t, RULES) == []
    assert len(plan.uncovered) <= len(base.uncovered)
    print(
        f"\nбез водителя {len(plan.uncovered)}/{len(base.uncovered)}, пустых км "
        f"{empty(plan) / 1000:.0f}/{empty(base) / 1000:.0f}, рейсов {len(trips)}"
    )
    if len(plan.uncovered) == len(base.uncovered):
        assert empty(plan) < empty(base)


def test_driver_with_a_bad_home_address_still_works() -> None:
    w = city()
    trips = [trip(w, "t", "A", 300)]
    t = w.travel()
    plan = assign(trips, [Driver("lost", 4)], t, time_limit_s=1)
    assert [x.key for x in plan.routes["lost"]] == ["t"]
    assert plan.warnings == ["Водитель lost: до дома нет дороги — поправьте адрес"]
    assert empty_drive(Driver("lost", 4), plan.routes["lost"], t) == (0, 0)
