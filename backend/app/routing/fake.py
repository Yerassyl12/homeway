"""Тестовый провайдер: расстояние по прямой × 1.3, скорость 40 км/ч. Сервер не нужен."""

import itertools
import math
from typing import Any

from app.geo.schemas import Point
from app.routing.provider import Leg, Matrix, Ring, Route

DETOUR = 1.3
SPEED_M_S = 40_000 / 3600


def haversine_m(a: Point, b: Point) -> float:
    r = 6_371_000
    dlat = math.radians(b.lat - a.lat)
    dlon = math.radians(b.lon - a.lon)
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(a.lat)) * math.cos(math.radians(b.lat)) * math.sin(dlon / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(h))


class FakeProvider:
    def __init__(self, closures: list[Ring] | None = None) -> None:
        # Тесты проверяют, какие перекрытия дошли до провайдера.
        self.closures = closures or []
        self.calls: list[str] = []

    async def status(self) -> dict[str, Any]:
        return {"version": "fake", "tileset_last_modified": 1795800000}

    def _leg(self, a: Point, b: Point) -> Leg:
        meters = haversine_m(a, b) * DETOUR
        return Leg(duration_s=round(meters / SPEED_M_S), distance_m=round(meters))

    async def matrix(self, sources: list[Point], targets: list[Point]) -> Matrix:
        self.calls.append("matrix")
        legs = [[self._leg(s, t) for t in targets] for s in sources]
        return Matrix(
            durations_s=[[leg.duration_s for leg in row] for row in legs],
            distances_m=[[leg.distance_m for leg in row] for row in legs],
        )

    async def route(self, points: list[Point]) -> Route:
        self.calls.append("route")
        legs = [self._leg(a, b) for a, b in itertools.pairwise(points)]
        return Route(
            duration_s=sum(leg.duration_s for leg in legs),
            distance_m=sum(leg.distance_m for leg in legs),
            legs=legs,
            geometry="",
        )
