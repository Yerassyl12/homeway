"""Плоский город для тестов: координаты в минутах езды (1 единица = 60 с = 700 м)."""

import math
import random

from app.dispatch.engine.model import Driver, Person, Travel

MIN = 60


class World:
    def __init__(self) -> None:
        self.at: dict[str, tuple[float, float]] = {}

    def add(self, key: str, x: float, y: float) -> str:
        self.at[key] = (x, y)
        return key

    def travel(self) -> Travel:
        t = Travel()
        t.venues = [k for k in self.at if k[0] in "vAB" and "p" not in k and "_" not in k]
        for a, (ax, ay) in self.at.items():
            for b, (bx, by) in self.at.items():
                d = math.hypot(ax - bx, ay - by)
                t.put(a, b, round(d * 60), round(d * 700))
        return t


def person(w: World, key: str, venue: str, x: float, y: float, exit_min: int = 300) -> Person:
    w.add(key, x, y)
    return Person(key, venue, exit_min * MIN)


def night(
    venues: int, per_venue: int, drivers: int, seed: int = 1
) -> tuple[World, list[Person], list[Driver]]:
    rnd = random.Random(seed)
    w, people = World(), []
    for v in range(venues):
        venue = w.add(f"v{v}", rnd.gauss(0, 4), rnd.gauss(0, 4))
        for i in range(per_venue):
            exit_min = rnd.choice([300, 330, 360, 390, 420])
            people.append(
                person(w, f"v{v}p{i}", venue, rnd.gauss(0, 10), rnd.gauss(0, 10), exit_min)
            )
    fleet = []
    for d in range(drivers):
        w.add(f"d{d}", rnd.gauss(0, 10), rnd.gauss(0, 10))
        fleet.append(Driver(f"d{d}", 6 if d % 6 == 0 else 4))
    return w, people, fleet
