"""Предварительный план (18:00): людей и адресов ещё нет, есть «примерно N» от заведений.

Результат — обещание водителям: сколько рейсов сегодня и предположительно из каких заведений.
"""

import heapq
from collections import Counter
from dataclasses import dataclass, field
from math import ceil

from app.dispatch.engine.model import Driver, Key, Travel


@dataclass
class Preliminary:
    venues: dict[Key, Counter[Key]]  # водитель → заведение → рейсов
    uncovered: Counter[Key] = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)

    def trips(self, driver: Key) -> int:
        return self.venues[driver].total()


def preliminary(
    expected: dict[Key, int],
    drivers: list[Driver],
    travel: Travel,
    *,
    seats: int = 4,
    max_trips: int = 5,
) -> Preliminary:
    """max_trips — больше рейсов за смену водителю без закрепления не обещаем."""
    left: Counter[Key] = Counter({v: ceil(n / seats) for v, n in expected.items() if n > 0})
    plan = Preliminary({d.key: Counter() for d in drivers})

    def near(d: Driver) -> list[Key]:
        options = [v for v in left if left[v] > 0 and (not d.venues or v in d.venues)]
        return sorted(options, key=lambda v: ((travel.get(d.key, v) or (10**9, 0))[0], str(v)))

    def take(d: Driver, v: Key) -> None:
        plan.venues[d.key][v] += 1
        left[v] -= 1

    # 1. Закреплённое число рейсов — сначала те, у кого меньше выбор заведений. Заведения чередуем.
    fixed = [d for d in drivers if d.fixed_trips is not None]
    for d in sorted(fixed, key=lambda d: (len(d.venues) or 10**6, str(d.key))):
        want = d.fixed_trips or 0
        while plan.trips(d.key) < want and (options := near(d)):
            take(d, min(options, key=lambda v: plan.venues[d.key][v]))
        if plan.trips(d.key) < want:
            plan.warnings.append(
                f"Водитель {d.key}: закреплено {want}, работы есть на {plan.trips(d.key)}"
            )

    # 2. Остальным — поровну: очередной рейс тому, у кого меньше всех.
    free = {str(d.key): d for d in drivers if d.fixed_trips is None}
    queue = [(0, len(d.venues) or 10**6, name) for name, d in free.items()]
    heapq.heapify(queue)
    while queue:
        n, width, name = heapq.heappop(queue)
        options = near(free[name])
        if n < max_trips and options:
            take(free[name], options[0])
            heapq.heappush(queue, (n + 1, width, name))

    plan.uncovered = +left
    for v, n in plan.uncovered.items():
        plan.warnings.append(f"Заведение {v}: не хватает водителей на {n} рейс(ов)")
    for d in free.values():
        if plan.trips(d.key) == 0:
            plan.warnings.append(f"Водителю {d.key} не хватило рейса")
    return plan
