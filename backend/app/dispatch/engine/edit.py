"""Ручная правка плана. Чистые функции: состояние + действие → новое состояние.

Запрещено только физически невозможное (EditError). Остальное — предупреждения: решает админ.
Время — секунды от начала смены. Ключи — строки.
"""

from contextlib import suppress
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Literal

from app.dispatch.engine.model import Driver, Rules, Travel, Trip
from app.dispatch.engine.ordering import best_order, cycle

MAX_PEOPLE = 6  # больше ни в одну машину не сядет


class EditError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Stop:
    item: str
    name: str
    exit_s: int
    lat: float
    lon: float


@dataclass(frozen=True)
class ETrip:
    key: str
    venue: str
    label: str
    driver: str | None
    stops: tuple[Stop, ...]  # в порядке высадки
    ready_s: int
    arrive_s: int
    drop_s: tuple[int, ...]
    distance_m: int
    manual: bool = False  # решил админ
    fixed_arrive: bool = False  # время на точке задал админ
    run: str = ""  # постоянный номер рейса

    @property
    def end_s(self) -> int:
        return self.drop_s[-1]

    @property
    def last(self) -> str:
        return self.stops[-1].item

    def plain(self) -> Trip:
        items = tuple(s.item for s in self.stops)
        return Trip(
            self.key,
            self.venue,
            items,
            self.ready_s,
            self.arrive_s,
            self.drop_s,
            self.distance_m,
        )


Trips = dict[str, ETrip]


@dataclass(frozen=True)
class Action:
    kind: Literal["assign", "swap", "move", "order", "add", "delete"]
    trip: str | None = None
    other: str | None = None  # swap: второй рейс; move: куда (None — «Без рейса»)
    driver: str | None = None  # None — без водителя
    item: str | None = None
    items: tuple[str, ...] = ()
    venue: str | None = None
    arrive_s: int | None = None


@dataclass
class Board:
    """Всё, что нужно правилам: рейсы, люди без рейса, водители, дороги, «сейчас»."""

    trips: Trips
    loose: dict[str, tuple[str, Stop]]  # человек → (заведение, данные)
    drivers: dict[str, Driver]
    names: dict[str, str]  # водители и заведения
    now_s: int
    travel: Travel
    rules: Rules = field(default_factory=Rules)
    steps: dict[str, str] = field(default_factory=dict)  # номер рейса → шаг водителя

    def started(self, t: ETrip) -> bool:
        """По нажатиям водителя, а пока их нет — по времени плана."""
        return t.run in self.steps or t.arrive_s <= self.now_s

    def finished(self, t: ETrip) -> bool:
        step = self.steps.get(t.run)
        return step in ("done", "cancelled") if step else t.end_s <= self.now_s


@dataclass(frozen=True)
class Warn:
    text: str
    trips: tuple[str, ...] = ()
    live: bool = False  # важно только в момент публикации, в план не записывается


def hhmm(seconds: int, start_minute: int = 18 * 60) -> str:
    total = (start_minute + seconds // 60) % 1440
    return f"{total // 60:02d}:{total % 60:02d}"


def retime(
    t: ETrip, stops: tuple[Stop, ...], travel: Travel, rules: Rules, *, keep_arrive: bool = True
) -> ETrip:
    """Рейс с этими людьми в этом порядке: время и километры заново."""
    arrive = max(s.exit_s for s in stops) - rules.arrive_before_s
    if t.fixed_arrive and keep_arrive:
        arrive = t.arrive_s
    ready = max(max(s.exit_s for s in stops), arrive)
    now, at, meters = ready + rules.boarding_s, t.venue, 0
    drops = []
    for s in stops:
        leg = travel.get(at, s.item)
        if leg is None:
            raise EditError("no_road", f"{s.name}: до адреса нет дороги — поправьте точку на карте")
        now += leg[0] + rules.drop_s
        meters += leg[1]
        drops.append(now)
        at = s.item
    return replace(
        t, stops=stops, ready_s=ready, arrive_s=arrive, drop_s=tuple(drops), distance_m=meters
    )


def insert(t: ETrip, s: Stop, travel: Travel, rules: Rules) -> ETrip:
    """Добавить человека туда, где объезд меньше. Порядок остальных — как решил админ."""
    options = [
        retime(t, (*t.stops[:i], s, *t.stops[i:]), travel, rules) for i in range(len(t.stops) + 1)
    ]
    return min(options, key=lambda o: (o.end_s, o.distance_m))


def _trip(b: Board, key: str | None) -> ETrip:
    t = b.trips.get(key or "")
    if t is None:
        raise EditError("trip_not_found", "Этого рейса уже нет")
    if b.finished(t):
        raise EditError("trip_finished", f"Рейс {t.label} уже закончился, его нельзя изменить")
    return t


def check_car(b: Board, driver: str | None, people: int, label: str) -> None:
    """Физически возможно ли: есть рабочая машина и хватает мест."""
    if driver is None:
        seats, who = MAX_PEOPLE, "Ни в одну машину"
    else:
        d = b.drivers.get(driver)
        if d is None:
            name = b.names.get(driver, "Водитель")
            raise EditError(
                "driver_unavailable", f"{name}: нет машины или дома, либо отмечен «не работает»"
            )
        seats, who = d.seats, f"В машину водителя {b.names[driver]}"
    if people > seats:
        raise EditError(
            "car_full", f"{who} не поместятся {people} чел. (рейс {label}), мест {seats}"
        )


def _without(b: Board, t: ETrip, item: str) -> ETrip | None:
    rest = tuple(s for s in t.stops if s.item != item)
    return replace(retime(t, rest, b.travel, b.rules), manual=True) if rest else None


def apply(b: Board, a: Action, new_key: str = "") -> Trips:
    """Новые рейсы. Исходное состояние не меняется."""
    trips = dict(b.trips)
    if a.kind == "assign":
        t = _trip(b, a.trip)
        check_car(b, a.driver, len(t.stops), t.label)
        trips[t.key] = replace(t, driver=a.driver, manual=True)
    elif a.kind == "swap":
        x, y = _trip(b, a.trip), _trip(b, a.other)
        if x.driver == y.driver:
            raise EditError("same_driver", "Эти рейсы у одного водителя — менять нечего")
        check_car(b, y.driver, len(x.stops), x.label)
        check_car(b, x.driver, len(y.stops), y.label)
        trips[x.key] = replace(x, driver=y.driver, manual=True)
        trips[y.key] = replace(y, driver=x.driver, manual=True)
    elif a.kind == "move":
        _move(b, a, trips)
    elif a.kind == "order":
        t = _trip(b, a.trip)
        by = {s.item: s for s in t.stops}
        if sorted(a.items) != sorted(by):
            raise EditError("wrong_people", "Список людей рейса изменился — обновите страницу")
        stops = tuple(by[i] for i in a.items)
        trips[t.key] = replace(retime(t, stops, b.travel, b.rules), manual=True)
    elif a.kind == "delete":
        del trips[_trip(b, a.trip).key]
    else:
        _add(b, a, trips, new_key)
    return trips


def _move(b: Board, a: Action, trips: Trips) -> None:
    item = a.item or ""
    source = next((t for t in trips.values() if any(s.item == item for s in t.stops)), None)
    if source is not None:
        _trip(b, source.key)
        venue, stop = source.venue, next(s for s in source.stops if s.item == item)
    elif item in b.loose:
        venue, stop = b.loose[item]
    else:
        raise EditError("person_not_found", "Этого человека уже нет в заявке")
    target = None if a.other is None else _trip(b, a.other)
    if target is source:
        raise EditError("same_trip", "Человек уже здесь")
    if target is not None:
        if target.venue != venue:
            raise EditError("other_venue", "Переносить можно только в рейс того же заведения")
        check_car(b, target.driver, len(target.stops) + 1, target.label)
        trips[target.key] = replace(insert(target, stop, b.travel, b.rules), manual=True)
    if source is not None:
        left = _without(b, source, item)
        if left is None:
            del trips[source.key]
        else:
            trips[source.key] = left


def _add(b: Board, a: Action, trips: Trips, key: str) -> None:
    if not a.items or len(set(a.items)) != len(a.items):
        raise EditError("wrong_people", "Выберите людей для рейса")
    stops = []
    for item in a.items:
        source = next((t for t in trips.values() if any(s.item == item for s in t.stops)), None)
        if source is not None:
            _trip(b, source.key)
            venue, stop = source.venue, next(s for s in source.stops if s.item == item)
            left = _without(b, source, item)
            if left is None:
                del trips[source.key]
            else:
                trips[source.key] = left
        elif item in b.loose:
            venue, stop = b.loose[item]
        else:
            raise EditError("person_not_found", "Этого человека уже нет в заявке")
        if venue != a.venue:
            raise EditError("other_venue", "В одном рейсе — люди только одного заведения")
        stops.append(stop)
    taken = {t.label for t in trips.values()} | {t.label for t in b.trips.values()}
    name = b.names.get(a.venue or "", "Рейс")
    n = next(n for n in range(1, len(taken) + 2) if f"{name}#{n}" not in taken)
    label = f"{name}#{n}"
    check_car(b, a.driver, len(stops), label)
    order = best_order(a.venue, [s.item for s in stops], b.travel)
    by = {s.item: s for s in stops}
    ordered = tuple(by[i] for i in order[0]) if order else tuple(stops)
    blank = ETrip(
        key=key,
        venue=a.venue or "",
        label=label,
        driver=a.driver,
        stops=ordered,
        ready_s=0,
        arrive_s=a.arrive_s or 0,
        drop_s=(0,),
        distance_m=0,
        manual=True,
        fixed_arrive=a.arrive_s is not None,
        run=key,
    )
    t = retime(blank, ordered, b.travel, b.rules)
    if t.end_s <= b.now_s:
        raise EditError("trip_finished", "Время этого рейса уже прошло — укажите время позже")
    trips[key] = t


def by_driver(trips: Trips) -> dict[str, list[ETrip]]:
    routes: dict[str, list[ETrip]] = {}
    for t in sorted(trips.values(), key=lambda t: (t.arrive_s, t.key)):
        if t.driver is not None:
            routes.setdefault(t.driver, []).append(t)
    return routes


def pair_warning(x: ETrip, y: ETrip, name: str, travel: Travel, rules: Rules) -> str | None:
    """Успевает ли водитель с рейса x на рейс y."""
    if y.arrive_s < x.end_s:
        return f"{name}: рейсы {x.label} и {y.label} пересекаются по времени"
    leg = travel.get(x.last, y.venue)
    if leg is None:
        return f"{name}: нет дороги от рейса {x.label} к рейсу {y.label}"
    spare = y.arrive_s - x.end_s - leg[0]
    if spare < 0:
        late = -(spare // 60)  # вверх: 30 секунд опоздания — это «1 мин»
        return f"{name} опоздает на {late} мин к рейсу {y.label} ({hhmm(y.arrive_s)})"
    if spare < rules.min_buffer_s:
        return f"{name}: запас всего {spare // 60} мин перед рейсом {y.label}"
    return None


def warnings(b: Board) -> list[Warn]:
    out: list[Warn] = []
    routes = by_driver(b.trips)
    for t in sorted(b.trips.values(), key=lambda t: (t.arrive_s, t.key)):
        if t.driver is None:
            out.append(Warn(f"Рейс {t.label} остался без водителя", (t.key,)))
        elif t.driver not in b.drivers:
            if not b.started(t):
                name = b.names.get(t.driver, "Водитель")
                out.append(Warn(f"{name} не работает, но у него рейс {t.label}", (t.key,)))
        else:
            d = b.drivers[t.driver]
            if d.venues and t.venue not in d.venues:
                where = b.names.get(t.venue, "")
                text = f"{b.names[d.key]} закреплён за другими заведениями, а рейс — «{where}»"
                out.append(Warn(f"{text} ({t.label})", (t.key,)))
        minutes = cycle(t.plain(), b.travel) // 60
        if cycle(t.plain(), b.travel) > b.rules.cycle_s:
            out.append(Warn(f"Рейс {t.label}: {minutes} мин — дольше часа", (t.key,)))
        exits = [s.exit_s for s in t.stops]
        if max(exits) - min(exits) > b.rules.window_s:
            wait = (max(exits) - min(exits)) // 60
            out.append(Warn(f"Рейс {t.label}: люди выходят с разницей {wait} мин", (t.key,)))
        if t.fixed_arrive and t.arrive_s > max(exits):
            wait = (t.arrive_s - max(exits)) // 60
            out.append(Warn(f"Рейс {t.label}: люди будут ждать машину {wait} мин", (t.key,)))
    for key, route in routes.items():
        for x, y in pairwise(route):
            problem = pair_warning(x, y, b.names.get(key, "Водитель"), b.travel, b.rules)
            if problem:
                out.append(Warn(problem, (x.key, y.key)))
    for d in b.drivers.values():
        n = len(routes.get(d.key, []))
        if d.fixed_trips is not None and n != d.fixed_trips:
            out.append(Warn(f"{b.names[d.key]}: указано рейсов {d.fixed_trips}, в плане {n}"))
        elif d.fixed_trips is None and d.promised is not None and n != d.promised:
            out.append(Warn(f"{b.names[d.key]}: обещано рейсов {d.promised}, в плане {n}"))
    for venue, stop in b.loose.values():
        where = b.names.get(venue, "")
        out.append(Warn(f"{stop.name} ({where}, {hhmm(stop.exit_s)}) — без рейса"))
    return out


def touched(before: Trips, after: Trips) -> list[str]:
    keys = [*before, *(k for k in after if k not in before)]
    return [k for k in keys if not same(before.get(k), after.get(k))]


def same(a: ETrip | None, b: ETrip | None) -> bool:
    """Одинаковы ли рейсы для водителя (отметка «решил админ» не в счёт)."""
    if a is None or b is None:
        return a is b
    return replace(a, manual=False) == replace(b, manual=False)


def changes(before: Trips, after: Trips, names: dict[str, str]) -> list[str]:
    """«Было → стало» для админа."""

    def who(driver: str | None) -> str:
        return "без водителя" if driver is None else names.get(driver, "Водитель")

    out = []
    for key in touched(before, after):
        old, new = before.get(key), after.get(key)
        if old is None and new is not None:
            people = ", ".join(s.name for s in new.stops)
            out.append(
                f"Новый рейс {new.label}, {hhmm(new.arrive_s)}: {who(new.driver)} — {people}"
            )
        elif new is None and old is not None:
            out.append(f"Рейс {old.label} удалён (был: {who(old.driver)})")
        elif old is not None and new is not None:
            parts = []
            if old.driver != new.driver:
                parts.append(f"{who(old.driver)} → {who(new.driver)}")
            was, now = {s.item: s.name for s in old.stops}, {s.item: s.name for s in new.stops}
            parts += [f"+ {name}" for item, name in now.items() if item not in was]
            parts += [f"− {name}" for item, name in was.items() if item not in now]
            if set(was) == set(now) and list(was) != list(now):
                parts.append("порядок: " + " → ".join(now.values()))
            if hhmm(old.arrive_s) != hhmm(new.arrive_s):
                parts.append(f"на точке {hhmm(old.arrive_s)} → {hhmm(new.arrive_s)}")
            out.append(f"Рейс {new.label}: {'; '.join(parts) or 'обновлён адрес или время'}")
    return out


def started_changes(before: Trips, after: Trips, b: Board) -> list[Warn]:
    out = []
    for key in touched(before, after):
        t = before.get(key) or after.get(key)
        if t is not None and b.steps.get(t.run) == "driving":
            out.append(
                Warn(
                    f"Рейс {t.label}: люди уже в машине — предупредите водителя по телефону",
                    (key,),
                    True,
                )
            )
        elif t is not None and b.started(t):
            out.append(
                Warn(
                    f"Рейс {t.label} уже начался — предупредите водителя по телефону", (key,), True
                )
            )
    return out


def refresh(b: Board, base: Trips, current: dict[str, tuple[str, Stop]]) -> Trips:
    """Подтянуть заявки: снятые уходят, адрес и время обновляются. Правки админа остаются.

    Начавшийся рейс едет по прежним данным. Законченный опубликованный — всегда как был.
    """
    done = {k: t for k, t in base.items() if b.finished(t)}
    gone = {s.item for t in done.values() for s in t.stops}
    trips: Trips = {}
    for key, t in b.trips.items():
        if key in done:
            continue
        started = b.started(t)
        stops = tuple(
            s if started else current[s.item][1]
            for s in t.stops
            if s.item in current and s.item not in gone
        )
        if stops == t.stops:
            trips[key] = t
        elif stops and started:
            drops = dict(zip((s.item for s in t.stops), t.drop_s, strict=True))
            trips[key] = replace(t, stops=stops, drop_s=tuple(drops[s.item] for s in stops))
        elif stops:
            try:
                trips[key] = retime(t, stops, b.travel, b.rules)
            except EditError:
                # До нового адреса нет дороги: в рейсе остаются остальные, человек — «Без рейса».
                kept: ETrip | None = None
                for stop in stops:
                    with suppress(EditError):
                        have = kept.stops if kept else ()
                        kept = retime(t, (*have, stop), b.travel, b.rules)
                if kept:
                    trips[key] = kept
    return trips | done


# --- Кому отдать рейс -------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    driver: str
    trips: int  # рейсов сейчас
    drive_s: int | None  # пустая дорога до точки забора
    reasons: tuple[str, ...]  # пусто — подходит
    possible: bool


def candidates(b: Board, key: str) -> list[Candidate]:
    t = _trip(b, key)
    routes = by_driver(b.trips)
    out = []
    for d in b.drivers.values():
        if d.key == t.driver:
            continue
        route = [x for x in routes.get(d.key, []) if x.key != key]
        earlier = [x for x in route if x.arrive_s <= t.arrive_s]
        later = [x for x in route if x.arrive_s > t.arrive_s]
        leg = b.travel.get(earlier[-1].last if earlier else d.key, t.venue)
        reasons, possible = [], True
        try:
            check_car(b, d.key, len(t.stops), t.label)
        except EditError as exc:
            reasons.append(exc.message)
            possible = False
        pairs = [*([(earlier[-1], t)] if earlier else []), *([(t, later[0])] if later else [])]
        for x, y in pairs:
            text = pair_warning(x, y, b.names[d.key], b.travel, b.rules)
            if text:
                reasons.append(text)
        if d.venues and t.venue not in d.venues:
            reasons.append("Закреплён за другими заведениями")
        if d.fixed_trips is not None and len(route) + 1 > d.fixed_trips:
            reasons.append(f"Будет рейсов {len(route) + 1}, указано {d.fixed_trips}")
        out.append(Candidate(d.key, len(route), leg[0] if leg else None, tuple(reasons), possible))
    far = 10**9
    return sorted(
        out,
        key=lambda c: (
            not c.possible,
            bool(c.reasons),
            far if c.drive_s is None else c.drive_s,
            c.trips,
            b.names[c.driver],
        ),
    )
