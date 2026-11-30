"""Правила ручной правки: плоский город, 1 единица = 1 минута = 700 м."""

import random
from dataclasses import replace

import pytest

from app.dispatch.engine.edit import (
    Action,
    Board,
    EditError,
    ETrip,
    Stop,
    Trips,
    apply,
    candidates,
    changes,
    refresh,
    retime,
    started_changes,
    warnings,
)
from app.dispatch.engine.model import Driver, Person, Rules
from app.dispatch.engine.repair import Repair
from tests.dispatch.world import MIN, World

A = Action


class Night:
    def __init__(self, *drivers: Driver) -> None:
        self.w = World()
        self.trips: Trips = {}
        self.loose: dict[str, tuple[str, Stop]] = {}
        self.drivers = {d.key: d for d in drivers}
        self.names = {d.key: d.key.upper() for d in drivers}
        for d in drivers:
            self.w.add(d.key, 0, 0)
        self.n = 0

    def venue(self, key: str, x: float, y: float) -> str:
        self.names[key] = key.upper()
        return self.w.add(key, x, y)

    def stop(self, x: float, y: float, exit_min: int) -> Stop:
        self.n += 1
        item = self.w.add(f"i_{self.n}", x, y)
        return Stop(item, f"Ч{self.n}", exit_min * MIN, x, y)

    def trip(self, key: str, venue: str, driver: str | None, *stops: Stop) -> None:
        blank = ETrip(key, venue, key, driver, stops, 0, 0, (0,), 0)
        self.trips[key] = retime(blank, stops, self.w.travel(), Rules())

    def board(self, now: int = 0) -> Board:
        return Board(
            dict(self.trips), dict(self.loose), self.drivers, self.names, now, self.w.travel()
        )


@pytest.fixture
def n() -> Night:
    """Два водителя, заведение vA в центре и vB в 10 минутах."""
    x = Night(Driver("d1", 4), Driver("d2", 4))
    x.venue("vA", 0, 0)
    x.venue("vB", 10, 0)
    x.trip("t1", "vA", "d1", x.stop(5, 0, 100), x.stop(6, 0, 100))
    x.trip("t2", "vB", "d1", x.stop(12, 0, 200))
    x.trip("t3", "vA", "d2", x.stop(0, 5, 100))
    return x


def texts(b: Board) -> str:
    return " | ".join(w.text for w in warnings(b))


def after(b: Board, a: Action) -> Board:
    trips = apply(b, a, "new")
    seen = {s.item for t in trips.values() for s in t.stops}
    everyone = {s.item: (t.venue, s) for t in b.trips.values() for s in t.stops} | b.loose
    loose = {k: v for k, v in everyone.items() if k not in seen}
    return replace(b, trips=trips, loose=loose)


def test_times_are_rebuilt_like_the_planner_does(n: Night) -> None:
    t = n.trips["t1"]
    assert t.arrive_s == 95 * MIN and t.ready_s == 100 * MIN
    assert t.drop_s == (111 * MIN, 113 * MIN)  # посадка 5 + дорога 5 + высадка 1; дорога 1 + 1
    assert t.distance_m == 4200 and warnings(n.board()) == []


def test_assign_unassign_and_swap(n: Night) -> None:
    b = n.board()
    out = apply(b, A("assign", trip="t2", driver="d2"))
    assert (out["t2"].driver, out["t2"].manual) == ("d2", True)
    assert b.trips["t2"].driver == "d1"  # исходное не тронуто
    off = after(b, A("assign", trip="t2"))
    assert "Рейс t2 остался без водителя" in texts(off)
    out = apply(b, A("swap", trip="t2", other="t3"))
    assert (out["t2"].driver, out["t3"].driver) == ("d2", "d1")
    with pytest.raises(EditError, match="одного водителя"):
        apply(b, A("swap", trip="t1", other="t2"))


def test_move_keeps_the_rest_of_the_order(n: Night) -> None:
    b = n.board()
    ordered = apply(b, A("order", trip="t1", items=("i_2", "i_1")))["t1"]
    assert [s.item for s in ordered.stops] == ["i_2", "i_1"] and ordered.distance_m == 4900
    b.trips["t1"] = ordered
    out = apply(b, A("move", item="i_4", other="t1"))
    items = [s.item for s in out["t1"].stops if s.item != "i_4"]
    assert items == ["i_2", "i_1"] and len(out["t1"].stops) == 3
    assert "t3" not in out  # последний человек ушёл — рейса нет
    loose = after(b, A("move", item="i_1"))
    assert list(loose.loose) == ["i_1"] and "Ч1 (VA, 19:40) — без рейса" in texts(loose)
    back = apply(loose, A("move", item="i_1", other="t1"))
    assert len(back["t1"].stops) == 2


def test_add_and_delete(n: Night) -> None:
    b = n.board()
    gone = after(b, A("delete", trip="t1"))
    assert set(gone.loose) == {"i_1", "i_2"}
    new = apply(gone, A("add", venue="vA", items=("i_2", "i_1"), driver="d2"), "new")["new"]
    assert [s.item for s in new.stops] == ["i_1", "i_2"]  # порядок выбрала система
    assert new.label == "VA#1" and new.manual and new.arrive_s == 95 * MIN
    late = after(gone, A("add", venue="vA", items=("i_1",), driver="d2", arrive_s=130 * MIN)).trips[
        "new"
    ]
    assert (late.arrive_s, late.ready_s) == (130 * MIN, 130 * MIN)
    taken = apply(b, A("add", venue="vA", items=("i_1", "i_4"), driver="d2"), "new")
    assert "t3" not in taken and len(taken["t1"].stops) == 1


@pytest.mark.parametrize(
    ("action", "code"),
    [
        (A("assign", trip="нет", driver="d2"), "trip_not_found"),
        (A("assign", trip="t1", driver="больной"), "driver_unavailable"),
        (A("assign", trip="big", driver="d2"), "car_full"),
        (A("swap", trip="big", other="t3"), "car_full"),
        (A("move", item="i_1", other="t2"), "other_venue"),
        (A("move", item="i_1", other="t1"), "same_trip"),
        (A("move", item="нет", other="t1"), "person_not_found"),
        (A("move", item="i_1", other="big"), "car_full"),
        (A("order", trip="t1", items=("i_1",)), "wrong_people"),
        (A("order", trip="t1", items=("i_1", "i_1")), "wrong_people"),
        (A("add", venue="vA", items=()), "wrong_people"),
        (A("add", venue="vA", items=("i_1", "i_1")), "wrong_people"),
        (A("add", venue="vA", items=("i_1", "i_3")), "other_venue"),
        (A("add", venue="vA", items=("нет",)), "person_not_found"),
        (A("add", venue="vA", items=("i_1",), driver="больной"), "driver_unavailable"),
    ],
)
def test_impossible_is_refused(n: Night, action: Action, code: str) -> None:
    n.drivers["bus"] = Driver("bus", 6)
    n.names["bus"] = "BUS"
    n.trip("big", "vA", "bus", *[n.stop(3, i, 100) for i in range(6)])
    with pytest.raises(EditError) as e:
        apply(n.board(), action, "new")
    assert e.value.code == code and e.value.message


def test_seventh_person_never_fits_even_without_a_driver(n: Night) -> None:
    n.trip("big", "vA", None, *[n.stop(3, i, 100) for i in range(6)])
    with pytest.raises(EditError) as e:
        apply(n.board(), A("move", item="i_1", other="big"))
    assert e.value.code == "car_full"


def test_finished_is_frozen_but_started_can_be_changed(n: Night) -> None:
    done = n.board(now=113 * MIN)
    for a in (
        A("assign", trip="t1", driver="d2"),
        A("delete", trip="t1"),
        A("move", item="i_1"),
        A("move", item="i_3", other="t1"),
        A("add", venue="vA", items=("i_1",)),
    ):
        with pytest.raises(EditError) as e:
            apply(done, a, "new")
        assert e.value.code == "trip_finished"
    started = n.board(now=96 * MIN)
    out = apply(started, A("assign", trip="t1", driver="d2"))
    (w,) = started_changes(started.trips, out, started.now_s)
    assert "t1 уже начался" in w.text
    n.loose["late"] = ("vA", n.stop(1, 1, 10))
    with pytest.raises(EditError, match="уже прошло"):
        apply(n.board(now=60 * MIN), A("add", venue="vA", items=("late",)), "new")


def test_no_road_is_explained(n: Night) -> None:
    b = n.board()
    n.loose["i_x"] = ("vA", Stop("i_x", "Далёкий", 100 * MIN, 1, 1))
    with pytest.raises(EditError, match="Далёкий: до адреса нет дороги"):
        apply(replace(b, loose=n.loose), A("move", item="i_x", other="t1"))


def test_late_overlap_and_small_spare() -> None:
    # t1 кончается в 111 (посадка 5, дорога 5, высадка 1); от дома до vB 5 минут.
    for exit_b, expected in [
        (106, "пересекаются"),
        (118, "D1 опоздает на 3 мин к рейсу t2 (19:53)"),
        (125, "запас всего 4 мин"),
        (126, None),
    ]:
        n = Night(Driver("d1", 4))
        n.venue("vA", 0, 0)
        n.venue("vB", 10, 0)
        n.trip("t1", "vA", "d1", n.stop(5, 0, 100))
        n.trip("t2", "vB", "d1", n.stop(12, 0, exit_b))
        got = texts(n.board())
        assert (got == "") if expected is None else (expected in got), (exit_b, got)


def test_half_a_minute_late_is_a_minute_not_zero() -> None:
    n = Night(Driver("d1", 4))
    n.venue("vA", 0, 0)
    n.venue("vB", 10, 0)
    n.trip("t1", "vA", "d1", n.stop(5, 0, 100))
    n.trip("t2", "vB", "d1", n.stop(12, 0, 121))
    n.trips["t2"] = replace(n.trips["t2"], arrive_s=116 * MIN - 30)
    assert "опоздает на 1 мин" in texts(n.board())


def test_other_warnings(n: Night) -> None:
    n.drivers["d1"] = Driver("d1", 4, venues=frozenset({"vB"}), fixed_trips=1)
    n.drivers["d2"] = Driver("d2", 4, promised=3)
    n.trip("t4", "vA", None, n.stop(0, 3, 300), n.stop(0, 4, 330))
    n.trip("t5", "vA", "ушёл", n.stop(0, 60, 400))
    n.names["ушёл"] = "УШЁЛ"
    n.w.add("i_far", 0, 0)
    n.trips["t3"] = replace(n.trips["t3"], fixed_arrive=True, arrive_s=110 * MIN)
    got = texts(n.board())
    for part in (
        "D1 закреплён за другими заведениями, а рейс — «VA» (t1)",
        "D1: указано рейсов 1, в плане 2",
        "D2: обещано рейсов 3, в плане 1",
        "t4 остался без водителя",
        "t4: люди выходят с разницей 30 мин",
        "УШЁЛ не работает, но у него рейс t5",
        "t5: 131 мин — дольше часа",
        "t3: люди будут ждать машину 10 мин",
    ):
        assert part in got, (part, got)


def test_what_was_and_what_is(n: Night) -> None:
    b = n.board()
    one = after(b, A("assign", trip="t2", driver="d2"))
    two = after(one, A("move", item="i_1"))
    three = after(two, A("add", venue="vA", items=("i_1",), driver="d2"))
    four = after(three, A("delete", trip="t3"))
    got = changes(b.trips, four.trips, n.names)
    assert got == [
        "Рейс t1: − Ч1",
        "Рейс t2: D1 → D2",
        "Рейс t3 удалён (был: D2)",
        "Новый рейс VA#1, 19:35: D2 — Ч1",
    ]
    flipped = apply(b, A("order", trip="t1", items=("i_2", "i_1")))
    assert changes(b.trips, flipped, n.names) == ["Рейс t1: порядок: Ч2 → Ч1"]
    back = apply(one, A("assign", trip="t2", driver="d1"))
    assert changes(b.trips, back, n.names) == []  # вернул как было


def test_requests_change_while_admin_edits(n: Night) -> None:
    b = n.board()
    base = dict(b.trips)
    b.trips = apply(b, A("assign", trip="t1", driver="d2"))
    people = {s.item: (t.venue, s) for t in base.values() for s in t.stops}
    assert refresh(b, base, people) == b.trips  # ничего не менялось
    del people["i_2"]
    venue, stop = people["i_3"]
    people["i_3"] = (venue, replace(stop, exit_s=230 * MIN))
    out = refresh(b, base, people)
    assert out["t1"].driver == "d2" and [s.item for s in out["t1"].stops] == ["i_1"]
    assert out["t2"].arrive_s == 225 * MIN
    del people["i_3"]
    assert "t2" not in refresh(b, base, people)


def test_refresh_started_and_finished(n: Night) -> None:
    base = dict(n.trips)
    people = {s.item: (t.venue, s) for t in base.values() for s in t.stops}
    del people["i_1"]
    people["i_2"] = ("vA", replace(people["i_2"][1], exit_s=150 * MIN))
    started = refresh(n.board(now=96 * MIN), base, people)["t1"]
    assert [s.item for s in started.stops] == ["i_2"] and started.drop_s == (113 * MIN,)
    b = n.board(now=113 * MIN)
    b.trips = {k: t for k, t in b.trips.items() if k != "t1"}  # удалил, а рейс успел закончиться
    b.trips["new"] = replace(base["t1"], key="new", arrive_s=200 * MIN)
    out = refresh(b, base, people)
    assert out["t1"] == base["t1"] and "new" not in out  # дважды никого не везём


def test_refresh_unreachable_new_address(n: Night) -> None:
    base = dict(n.trips)
    people = {s.item: (t.venue, s) for t in base.values() for s in t.stops}
    people["i_2"] = ("vA", replace(people["i_2"][1], lat=99.0))
    b = n.board()
    b.travel._cells.pop(("i_1", "i_2"))
    out = refresh(b, base, people)
    assert [s.item for s in out["t1"].stops] == ["i_1"]


def test_candidates_order_and_reasons() -> None:
    n = Night(
        Driver("far", 4),
        Driver("near", 4),
        Driver("mini", 1),
        Driver("busy", 4),
        Driver("own", 4),
        Driver("pinned", 4, venues=frozenset({"vB"}), fixed_trips=0),
        Driver("near2", 4),
    )
    n.venue("vA", 0, 0)
    n.venue("vB", 10, 0)
    n.w.add("far", 30, 0)
    n.w.add("near", 2, 0)
    n.w.add("near2", 0, 2)
    n.trip("t", "vA", "own", n.stop(5, 0, 100), n.stop(6, 0, 100))
    n.trip("x", "vB", "busy", n.stop(12, 0, 100))
    n.trip("later", "vA", "near", n.stop(1, 0, 300))
    got = candidates(n.board(), "t")
    assert [c.driver for c in got] == ["near2", "near", "far", "pinned", "busy", "mini"]
    by = {c.driver: c for c in got}
    assert by["near"].reasons == () and by["near"].trips == 1 and by["near"].drive_s == 120
    assert not by["mini"].possible and "не поместятся 2 чел." in by["mini"].reasons[0]
    assert by["busy"].possible and "пересекаются" in by["busy"].reasons[0]
    assert len(by["pinned"].reasons) == 2 and by["pinned"].possible
    assert got[-1].driver == "mini" and "own" not in by
    apply(n.board(), A("assign", trip="t", driver="busy"))  # админ может и так
    with pytest.raises(EditError):
        candidates(n.board(now=10**6), "t")


@pytest.mark.parametrize("seed", range(20))
def test_nobody_is_ever_lost_or_doubled(seed: int) -> None:
    rnd = random.Random(seed)
    n = Night(*[Driver(f"d{i}", rnd.choice([4, 6])) for i in range(5)])
    for v in ("vA", "vB"):
        n.venue(v, rnd.random() * 9, rnd.random() * 9)
    for i in range(8):
        stops = [n.stop(rnd.random() * 9, rnd.random() * 9, 100 + 5 * i) for _ in range(3)]
        n.trip(f"t{i}", rnd.choice(["vA", "vB"]), f"d{i % 5}", *stops)
    b = n.board(now=110 * MIN)
    everyone = sorted(s.item for t in b.trips.values() for s in t.stops)
    frozen = {k: t for k, t in b.trips.items() if t.end_s <= b.now_s}
    done = 0
    for step in range(200):
        keys, items = [*b.trips, None], rnd.sample(everyone, rnd.randint(1, 3))
        a = Action(
            rnd.choice(["assign", "swap", "move", "order", "add", "delete"]),
            trip=rnd.choice(keys),
            other=rnd.choice(keys),
            driver=rnd.choice([*n.drivers, None]),
            item=rnd.choice(everyone),
            items=tuple(items),
            venue=rnd.choice(["vA", "vB"]),
        )
        if a.kind == "order" and a.trip:
            members = [s.item for s in b.trips[a.trip].stops]
            a = replace(a, items=tuple(rnd.sample(members, len(members))))
        try:
            trips = apply(b, a, f"new{step}")
        except EditError:
            continue
        done += 1
        seen = [s.item for t in trips.values() for s in t.stops]
        assert len(seen) == len(set(seen))
        pool = {s.item: (t.venue, s) for t in b.trips.values() for s in t.stops} | b.loose
        b = replace(b, trips=trips, loose={k: v for k, v in pool.items() if k not in seen})
        assert sorted([*seen, *b.loose]) == everyone
        for t in trips.values():
            assert len(t.stops) == len(t.drop_s) and list(t.drop_s) == sorted(t.drop_s)
            assert len(t.stops) <= (n.drivers[t.driver].seats if t.driver else 6)
            assert len({pool[s.item][0] for s in t.stops}) == 1
        warnings(b)
    assert done > 20 and all(b.trips[k] == t for k, t in frozen.items())


def test_advice_keeps_a_pinned_route_even_when_it_cannot_be_driven_on_time() -> None:
    """Админ отдал d1 три рейса впритык. Средний отменён — остальные всё равно его."""
    n = Night(Driver("d1", 4, fixed_trips=1, venues=frozenset({"vB"})), Driver("d2", 4))
    n.venue("vA", 0, 0)
    n.venue("vB", 10, 0)
    for key, minute in (("t1", 100), ("x", 103), ("t2", 106)):
        n.trip(key, "vA", "d1", n.stop(9, 0, minute))
    people = {s.item: Person(s.item, t.venue, s.exit_s) for t in n.trips.values() for s in t.stops}
    del people[n.trips["x"].last]

    def repair(pinned: set[str]) -> Repair:
        return Repair(
            routes={"d1": [t.plain() for t in n.trips.values()], "d2": []},
            uncovered=[],
            people=people,
            drivers=n.drivers,
            now_s=0,
            travel=n.w.travel(),
            touched=set(),
            pinned=pinned,
        )

    kept = repair({"t1", "t2"}).options()
    assert all([t.key for t in o.routes["d1"]] == ["t1", "t2"] for o in kept)
    free = repair(set()).minimal()
    assert [t.key for t in free.routes["d1"]] != ["t1", "t2"]  # без решения админа — иначе


def test_one_meeting_time_for_everybody(n: Night) -> None:
    n.trip("mix", "vA", "d2", n.stop(1, 0, 300), n.stop(2, 0, 310))
    t = n.trips["mix"]
    assert (t.ready_s, t.arrive_s) == (310 * MIN, 305 * MIN)
