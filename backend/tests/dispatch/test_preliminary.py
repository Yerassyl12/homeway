from app.dispatch.engine.model import Driver, Travel
from app.dispatch.engine.preliminary import preliminary


def names(n: int) -> list[Driver]:
    return [Driver(f"d{i}", 4) for i in range(n)]


def test_trip_count_is_ceil_of_people_by_four_and_split_equally() -> None:
    p = preliminary({"A": 9, "B": 4, "C": 0}, names(2), Travel())  # 3 + 1 рейса
    assert [p.trips(f"d{i}") for i in range(2)] == [2, 2]
    assert not p.uncovered and not p.warnings


def test_pinned_first_then_the_rest_equally() -> None:
    erzhan = Driver("erzhan", 4, venues=frozenset({"A", "B"}), fixed_trips=2)
    p = preliminary({"A": 8, "B": 8, "C": 8}, [*names(2), erzhan], Travel())
    assert p.venues["erzhan"] == {"A": 1, "B": 1}
    assert [p.trips("d0"), p.trips("d1")] == [2, 2]


def test_narrow_pin_is_served_before_wide_one() -> None:
    wide = Driver("wide", 4, fixed_trips=1)
    narrow = Driver("narrow", 4, venues=frozenset({"A"}), fixed_trips=1)
    p = preliminary({"A": 4, "B": 4}, [wide, narrow], Travel())
    assert p.venues["narrow"] == {"A": 1} and p.venues["wide"] == {"B": 1}


def test_no_cap_unless_admin_set_it_and_shortage_of_work() -> None:
    assert preliminary({"A": 40}, names(1), Travel()).trips("d0") == 10
    p = preliminary({"A": 40}, [Driver("d0", 4, fixed_trips=5)], Travel())
    assert p.trips("d0") == 5 and p.uncovered == {"A": 5}
    assert p.warnings == ["Заведение A: не хватает водителей на 5 рейс(ов)"]
    p = preliminary({"A": 4}, [*names(2), Driver("x", 4, fixed_trips=3)], Travel())
    assert any("закреплено 3, работы есть на 1" in w for w in p.warnings)
    assert "Водителю d0 не хватило рейса" in p.warnings


def test_nearest_venue_to_home_is_preferred() -> None:
    t = Travel()
    t.put("d0", "A", 1200, 9000)
    t.put("d0", "B", 300, 2000)
    assert preliminary({"A": 4, "B": 8}, [Driver("d0", 4, fixed_trips=1)], t).venues["d0"] == {
        "B": 1
    }
