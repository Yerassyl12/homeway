"""Высадка по GPS: обычный рейс, светофор у чужого дома, проезд мимо, соседи, точность."""

from datetime import UTC, datetime, timedelta

from app.trips.dropoff import Fix, Home, dropped, metres, stays

T0 = datetime(2030, 1, 1, 0, 0, tzinfo=UTC)
LAT, LON = 43.25, 76.92
M_LAT = 1 / 111_000  # 1 метр по широте
A = Home("a", LAT, LON)
B = Home("b", LAT + 1000 * M_LAT, LON)  # 1 км севернее
C = Home("c", LAT + 2000 * M_LAT, LON)


class Track:
    """Машина едет на север по 10 с на точку."""

    def __init__(self) -> None:
        self.fixes: list[Fix] = []
        self.t = T0

    def at(self, north_m: float, seconds: int = 10, **kw: float) -> Track:
        self.fixes.append(Fix(self.t, LAT + north_m * M_LAT, LON, **kw))  # type: ignore[arg-type]
        self.t += timedelta(seconds=seconds)
        return self

    def stop(self, north_m: float, seconds: int) -> Track:
        for _ in range(seconds // 10 + 1):
            self.at(north_m)
        return self

    def drive(self, start_m: float, end_m: float, step: float = 140) -> Track:
        m = start_m
        while m < end_m:
            self.at(m)
            m += step
        return self


def test_normal_trip_everyone_dropped_in_order() -> None:
    t = Track().stop(0, 30).drive(150, 1000).stop(1000, 30).drive(1150, 2000).stop(2000, 200)
    got = dropped(t.fixes, [A, B, C], set())
    assert list(got) == ["a", "b", "c"]
    assert got["a"] == T0 and got["b"] > got["a"]


def test_red_light_near_someone_elses_home_is_not_a_drop() -> None:
    # Следующий по порядку — A, но машина 20 с стоит у дома B (светофор) и едет дальше.
    t = Track().drive(-500, 1000).stop(1000, 20).drive(1150, 1500)
    assert dropped(t.fixes, [A, B], set()) == {}
    # Стояла 40 с у B (не по порядку) — значит, высадили.
    t = Track().drive(-500, 1000).stop(1000, 50).drive(1150, 1500)
    assert set(dropped(t.fixes, [A, B], set())) == {"b"}


def test_passing_by_without_stopping() -> None:
    t = Track().drive(-500, 1500, step=60)
    assert dropped(t.fixes, [A, B], set()) == {}


def test_neighbours_one_stop() -> None:
    near = Home("n", LAT + 20 * M_LAT, LON)
    t = Track().stop(0, 30).drive(150, 600)
    assert set(dropped(t.fixes, [A, near, B], set())) == {"a", "n"}


def test_last_person_needs_three_minutes_if_the_car_does_not_leave() -> None:
    assert dropped(Track().stop(0, 120).fixes, [A], set()) == {}
    assert set(dropped(Track().stop(0, 190).fixes, [A], set())) == {"a"}


def test_bad_accuracy_is_ignored_and_already_done_skipped() -> None:
    t = Track()
    for _ in range(5):
        t.at(0, accuracy_m=90)
    t.drive(150, 600)
    assert dropped(t.fixes, [A, B], set()) == {}
    t2 = Track().stop(1000, 30).drive(1150, 1500)
    assert set(dropped(t2.fixes, [A, B], {"a"})) == {
        "b"
    }  # A уже высажен — B следующий, 15 с хватит


def test_stays_and_metres() -> None:
    assert 995 <= metres(LAT, LON, LAT + 1000 * M_LAT, LON) <= 1005
    assert stays([]) == [] and stays(Track().drive(0, 500).fixes) == []
    (s,) = stays(Track().stop(0, 30).fixes)
    assert s.end - s.start == timedelta(seconds=30)
