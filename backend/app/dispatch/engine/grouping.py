"""Группы людей по машинам внутри одного заведения.

Метод «экономии»: начинаем с «каждый отдельно» и объединяем пары групп, где совместный маршрут
короче всего относительно двух раздельных (это и есть «по пути»: у противоположных направлений
экономии нет). Затем распускаем мелкие группы: водителей не хватает, лишний рейс дороже крюка.
"""

from collections import defaultdict

from app.dispatch.engine.model import Grouping, Key, Person, Rules, Travel
from app.dispatch.engine.ordering import best_order, make_trip

Group = tuple[Person, ...]


class _Venue:
    def __init__(self, venue: Key, travel: Travel, rules: Rules) -> None:
        self.venue, self.travel, self.rules = venue, travel, rules
        self._found: dict[frozenset[Key], tuple[int, Key] | None] = {}

    def _best(self, group: Group) -> tuple[int, Key] | None:
        """(время в пути, последний пассажир) лучшего порядка высадки."""
        keys = frozenset(p.key for p in group)
        if keys not in self._found:
            found = best_order(self.venue, [p.key for p in group], self.travel)
            self._found[keys] = (found[1], found[0][-1]) if found else None
        return self._found[keys]

    def cost(self, group: Group) -> int | None:
        best = self._best(group)
        return best[0] if best else None

    def joint(self, group: Group, cap: int) -> int | None:
        """Время совместного маршрута или None, если так ехать нельзя."""
        if len(group) > cap:
            return None
        exits = [p.exit_s for p in group]
        if max(exits) - min(exits) > self.rules.window_s:
            return None
        best = self._best(group)
        if best is None:
            return None
        drive, last = best
        r = self.rules
        hour = (max(exits) - min(exits)) + r.arrive_before_s + r.boarding_s + drive
        hour += r.drop_s * len(group) + self.travel.to_next(last)
        return drive if hour <= r.cycle_s else None

    def merge(self, groups: list[Group], cap: int, *, only_saving: bool) -> list[Group]:
        while True:
            best: tuple[int, int, int] | None = None
            for i, a in enumerate(groups):
                for j in range(i + 1, len(groups)):
                    joint = self.joint(a + groups[j], cap)
                    if joint is None:
                        continue
                    saving = (self.cost(a) or 0) + (self.cost(groups[j]) or 0) - joint
                    if only_saving and saving <= 0:
                        continue
                    if best is None or saving > best[0]:
                        best = (saving, i, j)
            if best is None:
                return groups
            _, i, j = best
            merged = groups[i] + groups[j]
            groups = [g for k, g in enumerate(groups) if k not in (i, j)] + [merged]

    def dissolve(self, groups: list[Group], cap: int) -> list[Group]:
        """Раздать людей самой мелкой группы по другим машинам, если все помещаются."""
        for small in sorted(groups, key=len):
            rest = [g for g in groups if g is not small]
            for person in small:
                options = [
                    (joint - (self.cost(g) or 0), k)
                    for k, g in enumerate(rest)
                    if (joint := self.joint((*g, person), cap)) is not None
                ]
                if not options:
                    break
                k = min(options)[1]
                rest[k] = (*rest[k], person)
            else:
                return self.dissolve(rest, cap)
        return groups


def build_groups(
    people: list[Person], travel: Travel, rules: Rules | None = None, *, big_trips: int = 0
) -> Grouping:
    """big_trips — сколько рейсов за смену могут взять 7-местные машины (группы по 5–6)."""
    rules = rules or Rules()
    result = Grouping()
    by_venue: dict[Key, list[Person]] = defaultdict(list)
    for p in people:
        if travel.get(p.venue, p.key) is None:
            result.unreachable.append(p.key)
        else:
            by_venue[p.venue].append(p)

    for venue, members in by_venue.items():
        v = _Venue(venue, travel, rules)
        groups: list[Group] = [(p,) for p in sorted(members, key=lambda p: (p.exit_s, str(p.key)))]
        groups = v.merge(groups, rules.small_car, only_saving=True)
        groups = v.merge(groups, rules.small_car, only_saving=False)
        groups = v.dissolve(groups, rules.small_car)
        if big_trips > 0:
            bigger = v.dissolve(list(groups), rules.big_car)
            used = sum(len(g) > rules.small_car for g in bigger)
            if len(bigger) < len(groups) and used <= big_trips:
                groups, big_trips = bigger, big_trips - used
        for n, group in enumerate(sorted(groups, key=lambda g: max(p.exit_s for p in g))):
            trip = make_trip(f"{venue}#{n + 1}", venue, list(group), travel, rules)
            if trip is not None:
                result.trips.append(trip)
    return result
