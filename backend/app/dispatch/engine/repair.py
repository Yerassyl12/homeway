"""Починка опубликованного плана после поздних изменений. Пересчитываются только затронутые рейсы.

Начавшиеся рейсы (водитель уже на точке) не двигаем. Вариант 1 — минимум изменений. Вариант 2 —
ещё и вернуть рейс тому, кто его потерял: сначала рейс без водителя, потом от того, у кого больше.
"""

from dataclasses import dataclass, field, replace
from itertools import pairwise

from app.dispatch.engine.assign import fits, may_drive, shortage
from app.dispatch.engine.grouping import build_groups
from app.dispatch.engine.model import Driver, Key, Person, Rules, Travel, Trip
from app.dispatch.engine.ordering import cycle, make_trip

Routes = dict[Key, list[Trip]]


@dataclass
class Option:
    routes: Routes
    uncovered: list[Trip]
    notes: list[str] = field(default_factory=list)


@dataclass
class Repair:
    """Состояние: план «до», люди и водители «сейчас»."""

    routes: Routes
    uncovered: list[Trip]
    people: dict[Key, Person]
    drivers: dict[Key, Driver]
    now_s: int
    travel: Travel
    rules: Rules = field(default_factory=Rules)
    # Водитель → заведение, где его рейс отменился: «никто не вышел», он свободен прямо сейчас.
    released: dict[Key, Key] = field(default_factory=dict)
    # У кого поменялись время или адрес. None — неизвестно, пересчитать все рейсы.
    touched: set[Key] | None = None
    # Рейсы, о которых решил админ: водителя, состав и порядок система не меняет.
    pinned: set[str] = field(default_factory=set)
    fixed_time: set[str] = field(default_factory=set)  # время на точке задал админ

    begun: set[str] = field(default_factory=set)  # водитель уже нажал «Еду на точку»

    def __post_init__(self) -> None:
        # Админ сказал «всё равно отдать»: такая пара рейсов подряд — не повод отбирать рейс.
        self.accepted = {
            (d, a.key, b.key)
            for d, route in self.routes.items()
            for a, b in pairwise(sorted(route, key=lambda t: t.arrive_s))
            if a.key in self.pinned or b.key in self.pinned
        }
        self.limit = {
            d: max(x.fixed_trips, len(self.routes.get(d, [])))
            if any(t.key in self.pinned for t in self.routes.get(d, []))
            else x.fixed_trips
            for d, x in self.drivers.items()
            if x.fixed_trips is not None
        }
        self.owner = {t.key: d for d, route in self.routes.items() for t in route}

    def chosen(self, driver: Key, t: Trip) -> bool:
        """Этот рейс этому водителю отдал сам админ."""
        return t.key in self.pinned and self.owner.get(t.key) == driver

    def started(self, t: Trip) -> bool:
        return t.key in self.begun or t.arrive_s <= self.now_s

    def chain(self, driver: Key, route: list[Trip]) -> list[Trip]:
        """Маршрут для проверки «успевает»: с учётом места, где водитель освободился."""
        if driver not in self.released:
            return route
        venue = self.released[driver]
        # Освободился сейчас — запас между рейсами ему не нужен.
        free_s = self.now_s - self.rules.min_buffer_s
        here = Trip("", venue, (venue,), 0, self.now_s - 1, (free_s,), 0)
        return sorted([*route, here], key=lambda t: t.arrive_s)

    def allowed(self, driver: Key, route: list[Trip]) -> bool:
        d = self.drivers[driver]
        if driver in self.limit and len(route) > self.limit[driver]:
            return False
        return all(
            may_drive(d, t) or self.chosen(driver, t) for t in route if not self.started(t)
        ) and all(
            (driver, a.key, b.key) in self.accepted or fits(a, b, self.travel, self.rules)
            for a, b in pairwise(self.chain(driver, route))
            if not self.started(b)
        )

    def with_trip(self, driver: Key, route: list[Trip], trip: Trip) -> list[Trip] | None:
        new = sorted([*route, trip], key=lambda t: t.arrive_s)
        late = trip.arrive_s <= self.now_s or not self.allowed(driver, new)
        return None if late else new

    def detour(self, route: list[Trip], trip: Trip) -> int:
        before = [t for t in route if t.arrive_s < trip.arrive_s]
        if not before:
            return 0
        drive = (self.travel.get(before[-1].last, trip.venue) or (10**6, 0))[0]
        return drive + 2 * shortage(before[-1], trip, self.travel, self.rules)

    # --- Шаг 1: рейсы по новому списку людей ---------------------------------------------

    def _refresh(self, t: Trip, seats: int) -> Trip | None:
        """Рейс с оставшимися людьми; None — рейса больше нет (или никто в него не помещается)."""
        left = [self.people[k] for k in t.people if k in self.people]
        if self.started(t):
            keep = [(k, s) for k, s in zip(t.people, t.drop_s, strict=True) if k in self.people]
            if not keep:
                return None
            return replace(t, people=tuple(k for k, _ in keep), drop_s=tuple(s for _, s in keep))
        if self.touched is not None and len(left) == len(t.people):
            if not self.touched & set(t.people):
                return t
        if t.key in self.pinned:
            return self._same_order(t, left)
        low, high = t.ready_s - self.rules.window_s, t.ready_s + self.rules.window_s
        same = [p for p in left if p.venue == t.venue and low <= p.exit_s <= high][:seats]
        while same and (
            max(p.exit_s for p in same) - min(p.exit_s for p in same) > self.rules.window_s
        ):
            same.remove(max(same, key=lambda p: abs(p.exit_s - t.ready_s)))
        new = make_trip(t.key, t.venue, same, self.travel, self.rules) if same else None
        while new is not None and len(same) > 1 and cycle(new, self.travel) > self.rules.cycle_s:
            # Не укладываемся в час — высаживаем из группы изменившегося, иначе самого дальнего.
            last = new.last
            changed = self.touched or set()
            same.sort(key=lambda p, z=last: (p.key in changed, p.key == z))  # type: ignore[misc]
            same.pop()
            new = make_trip(t.key, t.venue, same, self.travel, self.rules)
        return new

    def _same_order(self, t: Trip, people: list[Person]) -> Trip | None:
        """Рейс админа с новыми временем и адресами: состав и порядок — как он решил."""
        if not people:
            return None
        arrive = max(p.exit_s for p in people) - self.rules.arrive_before_s
        if t.key in self.fixed_time:
            arrive = t.arrive_s
        ready = max(arrive, *(p.exit_s for p in people))
        now, at, meters, drops = ready + self.rules.boarding_s, t.venue, 0, []
        for p in people:
            leg = self.travel.get(at, p.key)
            if leg is None:
                return None
            now += leg[0] + self.rules.drop_s
            meters += leg[1]
            drops.append(now)
            at = p.key
        keys = tuple(p.key for p in people)
        return Trip(t.key, t.venue, keys, ready, arrive, tuple(drops), meters)

    def minimal(self) -> Option:
        routes: Routes = {k: [] for k in self.drivers}
        pool: list[Trip] = []
        placed: set[Key] = set()
        notes = []
        all_routes = [*self.routes.items(), (None, self.uncovered)]
        for driver, old in all_routes:
            for t in old:
                seats = self.drivers[driver].seats if driver in self.drivers else 6
                new = self._refresh(t, max(seats, len(t.people)))
                if new is None:
                    notes.append(f"Рейс {t.key} больше не нужен")
                    continue
                placed.update(new.people)
                if set(new.people) != set(t.people) or new.ready_s != t.ready_s:
                    notes.append(f"Рейс {t.key}: теперь {len(new.people)} чел., порядок обновлён")
                # Начавшийся рейс остаётся у водителя, даже если тот отмечен «не работает».
                if driver is not None and self.started(new):
                    routes.setdefault(driver, []).append(new)
                elif driver in self.drivers and self.chosen(driver, new):
                    routes[driver].append(new)  # решил админ — не отбираем
                elif driver in self.drivers and self.allowed(driver, [*routes[driver], new]):
                    routes[driver].append(new)
                else:
                    pool.append(new)

        loose = [p for k, p in self.people.items() if k not in placed]
        loose = self._board(loose, routes, pool, notes)
        numbers = 0
        for t in build_groups(loose, self.travel, self.rules).trips:
            numbers += 1
            pool.append(replace(t, key=f"{t.venue}#доп{numbers}"))

        uncovered = []
        origin = {t.key: d for d, r in self.routes.items() for t in r}
        for t in sorted(pool, key=lambda t: t.arrive_s):
            best = self._cheapest(routes, t, prefer=origin.get(t.key))
            if best is None:
                uncovered.append(t)
                notes.append(f"Рейс {t.key} остался без водителя")
            else:
                driver, route = best
                routes[driver] = route
                if origin.get(t.key) != driver:
                    notes.append(f"Рейс {t.key} передать водителю {driver}")
        return Option(routes, uncovered, notes)

    def _board(
        self, loose: list[Person], routes: Routes, pool: list[Trip], notes: list[str]
    ) -> list[Person]:
        """Посадить новых людей в уже идущие по плану машины, где есть место."""
        rest = []
        for p in loose:
            choices: list[tuple[int, list[Trip], int, Trip]] = []
            for driver, route in [*routes.items(), (None, pool)]:
                seats = self.drivers[driver].seats if driver in self.drivers else 4
                for i, t in enumerate(route):
                    if t.key in self.pinned:
                        continue
                    if t.venue != p.venue or self.started(t) or len(t.people) >= seats:
                        continue
                    members = [*(self.people[k] for k in t.people), p]
                    exits = [m.exit_s for m in members]
                    if max(exits) - min(exits) > self.rules.window_s:
                        continue
                    new = make_trip(t.key, t.venue, members, self.travel, self.rules)
                    if new is None or cycle(new, self.travel) > self.rules.cycle_s:
                        continue
                    trial = [*route[:i], new, *route[i + 1 :]]
                    if driver is None or self.allowed(driver, trial):
                        choices.append((new.end_s - t.end_s, route, i, new))
            if not choices:
                rest.append(p)
                continue
            _, route, i, new = min(choices, key=lambda c: c[0])
            route[i] = new
            notes.append(f"{p.key} — в машину {new.key}")
        return rest

    def _cheapest(
        self, routes: Routes, t: Trip, prefer: Key | None
    ) -> tuple[Key, list[Trip]] | None:
        options = []
        for driver in self.drivers:
            new = self.with_trip(driver, routes[driver], t)
            if new is not None:
                lost = len(self.routes.get(driver, [])) - len(routes[driver])
                # Сначала прежний водитель, потом потерявшие рейс, потом кому ближе.
                rank = (driver != prefer, -max(lost, 0), self.detour(routes[driver], t))
                options.append((rank, driver, new))
        if not options:
            return None
        _, driver, new = min(options, key=lambda o: o[0])
        return driver, new

    # --- Шаг 2: никто не теряет рейсы ------------------------------------------------------

    def keep_promises(self, base: Option) -> Option | None:
        routes = {k: list(v) for k, v in base.routes.items()}
        uncovered, notes = list(base.uncovered), list(base.notes)
        before = {k: len(self.routes.get(k, [])) for k in self.drivers}
        changed = False
        for driver in sorted(self.drivers, key=lambda k: len(routes[k]) - before[k]):
            while len(routes[driver]) < before[driver]:
                move = self._find_for(driver, routes, uncovered, before)
                if move is None:
                    break
                donor, t, new = move
                was = len(routes[driver])
                if donor is None:
                    uncovered.remove(t)
                    notes.append(f"Водителю {driver} ({was} → {was + 1}) — рейс {t.key}")
                else:
                    n = len(routes[donor])
                    routes[donor] = [x for x in routes[donor] if x.key != t.key]
                    notes.append(
                        f"Водителю {driver} ({was} → {was + 1}) — рейс {t.key} "
                        f"от водителя {donor} ({n} → {n - 1})"
                    )
                routes[driver] = new
                changed = True
        return Option(routes, uncovered, notes) if changed else None

    def _find_for(
        self, driver: Key, routes: Routes, uncovered: list[Trip], before: dict[Key, int]
    ) -> tuple[Key | None, Trip, list[Trip]] | None:
        for t in uncovered:
            if (new := self.with_trip(driver, routes[driver], t)) is not None:
                return None, t, new
        mine = len(routes[driver])
        best: tuple[tuple[int, int], Key, Trip, list[Trip]] | None = None
        for donor, route in routes.items():
            d = self.drivers.get(donor)
            # У донора должно остаться не меньше, чем станет у получателя.
            if d is None or d.fixed_trips is not None or len(route) - 1 < mine + 1:
                continue
            for t in route:
                if self.started(t) or t.key in self.pinned:
                    continue
                rest = [x for x in route if x is not t]
                new = self.with_trip(driver, routes[driver], t)
                if new is None or not self.allowed(donor, rest):
                    continue
                rank = (-len(route), self.detour(routes[driver], t))
                if best is None or rank < best[0]:
                    best = (rank, donor, t, new)
        return None if best is None else best[1:]

    def options(self) -> list[Option]:
        first = self.minimal()
        second = self.keep_promises(first)
        return [second, first] if second else [first]
