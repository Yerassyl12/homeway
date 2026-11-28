"""Провайдер маршрутов поверх Valhalla (свой сервер, карта OpenStreetMap).

- Ночью пробок нет: считаем без трафика, время × routing_duration_factor.
- Точка «притягивается» к дороге в радиусе SNAP_RADIUS_M, иначе — UnreachablePoint с номером.
- Большие матрицы режутся на блоки BLOCK×BLOCK и считаются параллельно (не больше PARALLEL).
- Перекрытия (exclude_polygons) уходят в КАЖДЫЙ запрос — и в маршрут, и в матрицу.
"""

import asyncio
from typing import Any

import httpx

from app.geo.schemas import Point
from app.routing import polyline
from app.routing.provider import (
    Leg,
    Matrix,
    Ring,
    Route,
    RoutingUnavailable,
    UnreachablePoint,
)

BLOCK = 100
PARALLEL = 8
SNAP_RADIUS_M = 200
# Коды ошибок Valhalla: рядом с точкой нет дороги / точки в несвязанных частях дорожной сети
# (двор, закрытая территория) / между точками нет пути.
NO_EDGES_NEAR = {171}
UNCONNECTED = {170}
NO_PATH = {442, 443}
# Точка, заведомо связанная с городской сетью (пр. Абая / ул. Розыбакиева) — для поиска
# «оторванных» точек.
CITY_CENTER = Point(lat=43.2389, lon=76.8897)


class ValhallaError(Exception):
    def __init__(self, code: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code


def _location(p: Point) -> dict[str, float]:
    return {"lat": p.lat, "lon": p.lon, "search_cutoff": SNAP_RADIUS_M}


def _blocks(n: int, size: int) -> list[tuple[int, int]]:
    return [(start, min(start + size, n)) for start in range(0, n, size)]


class ValhallaProvider:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        base_url: str,
        duration_factor: float = 1.0,
        closures: list[Ring] | None = None,
    ) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.duration_factor = duration_factor
        self.closures = closures or []
        self._limit = asyncio.Semaphore(PARALLEL)

    # --- HTTP -----------------------------------------------------------------------------

    def _body(self, extra: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {"costing": "auto", "units": "kilometers", **extra}
        if self.closures:
            body["exclude_polygons"] = [[list(pt) for pt in ring] for ring in self.closures]
        return body

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        async with self._limit:
            try:
                response = await self.http.post(f"{self.base_url}{path}", json=body)
            except httpx.HTTPError as exc:
                raise RoutingUnavailable() from exc
        if response.status_code >= 500:
            raise RoutingUnavailable()
        data: dict[str, Any] = response.json()
        if response.status_code >= 400:
            raise ValhallaError(data.get("error_code"), str(data.get("error", "")))
        return data

    async def _first_unreachable(self, points: list[Point]) -> int:
        """Какая точка далеко от дороги (Valhalla сам номер не сообщает)."""
        found: Any = await self._post(
            "/locate", {"costing": "auto", "locations": [_location(p) for p in points]}
        )
        items: list[dict[str, Any]] = found if isinstance(found, list) else []
        for index, item in enumerate(items):
            if not item.get("edges"):
                return index
        return 0

    def _seconds(self, value: float | None) -> int | None:
        return None if value is None else round(value * self.duration_factor)

    @staticmethod
    def _meters(km: float | None) -> int | None:
        return None if km is None else round(km * 1000)

    # --- Матрица ------------------------------------------------------------------------

    async def _isolated(self, points: list[Point]) -> set[int]:
        """Какие точки оторваны от городской сети (из центра до них не доехать)."""

        async def check(index: int, p: Point) -> int | None:
            try:
                await self._matrix_request([CITY_CENTER], [p])
            except ValhallaError as exc:
                if exc.code in UNCONNECTED | NO_EDGES_NEAR:
                    return index
                raise
            return None

        found = await asyncio.gather(*(check(i, p) for i, p in enumerate(points)))
        return {i for i in found if i is not None}

    async def _matrix_block(
        self, sources: list[Point], targets: list[Point]
    ) -> tuple[list[list[int | None]], list[list[int | None]]]:
        """Блок матрицы. Одна «оторванная» точка не ломает весь блок: её клетки — None."""
        try:
            return await self._matrix_request(sources, targets)
        except ValhallaError as exc:
            if exc.code not in UNCONNECTED:
                raise
        bad = await self._isolated(sources + targets)
        good_src = [i for i in range(len(sources)) if i not in bad]
        good_dst = [j for j in range(len(targets)) if len(sources) + j not in bad]
        durations: list[list[int | None]] = [[None] * len(targets) for _ in sources]
        distances: list[list[int | None]] = [[None] * len(targets) for _ in sources]
        if good_src and good_dst:
            try:
                sub_d, sub_m = await self._matrix_request(
                    [sources[i] for i in good_src], [targets[j] for j in good_dst]
                )
            except ValhallaError as exc:
                if exc.code not in UNCONNECTED:
                    raise
                return durations, distances
            for row, i in enumerate(good_src):
                for col, j in enumerate(good_dst):
                    durations[i][j] = sub_d[row][col]
                    distances[i][j] = sub_m[row][col]
        return durations, distances

    async def _matrix_request(
        self, sources: list[Point], targets: list[Point]
    ) -> tuple[list[list[int | None]], list[list[int | None]]]:
        data = await self._post(
            "/sources_to_targets",
            self._body(
                {
                    "sources": [_location(p) for p in sources],
                    "targets": [_location(p) for p in targets],
                }
            ),
        )
        durations: list[list[int | None]] = []
        distances: list[list[int | None]] = []
        if "sources_to_targets" in data:
            for row in data["sources_to_targets"]:
                durations.append([self._seconds(c.get("time")) for c in row])
                distances.append([self._meters(c.get("distance")) for c in row])
        else:  # «плоский» формат новых версий
            for row in data["durations"]:
                durations.append([self._seconds(v) for v in row])
            for row in data["distances"]:
                distances.append([self._meters(v) for v in row])
        return durations, distances

    async def matrix(self, sources: list[Point], targets: list[Point]) -> Matrix:
        if not sources or not targets:
            return Matrix(durations_s=[[] for _ in sources], distances_m=[[] for _ in sources])
        src_blocks = _blocks(len(sources), BLOCK)
        dst_blocks = _blocks(len(targets), BLOCK)
        jobs = [(s, t) for s in src_blocks for t in dst_blocks]
        try:
            parts = await asyncio.gather(
                *(self._matrix_block(sources[s0:s1], targets[t0:t1]) for (s0, s1), (t0, t1) in jobs)
            )
        except ValhallaError as exc:
            if exc.code in NO_EDGES_NEAR:
                raise UnreachablePoint(await self._first_unreachable(sources + targets)) from exc
            raise RoutingUnavailable() from exc

        durations: list[list[int | None]] = [[None] * len(targets) for _ in sources]
        distances: list[list[int | None]] = [[None] * len(targets) for _ in sources]
        for ((s0, _), (t0, _)), (block_d, block_m) in zip(jobs, parts, strict=True):
            for i, (row_d, row_m) in enumerate(zip(block_d, block_m, strict=True)):
                durations[s0 + i][t0 : t0 + len(row_d)] = row_d
                distances[s0 + i][t0 : t0 + len(row_m)] = row_m
        return Matrix(durations_s=durations, distances_m=distances)

    # --- Маршрут ------------------------------------------------------------------------

    async def route(self, points: list[Point]) -> Route:
        try:
            data = await self._post(
                "/route", self._body({"locations": [_location(p) for p in points]})
            )
        except ValhallaError as exc:
            if exc.code in NO_EDGES_NEAR:
                raise UnreachablePoint(await self._first_unreachable(points)) from exc
            if exc.code in UNCONNECTED:
                bad = await self._isolated(points)
                raise UnreachablePoint(min(bad) if bad else len(points) - 1) from exc
            if exc.code in NO_PATH:
                raise UnreachablePoint(len(points) - 1) from exc
            raise RoutingUnavailable() from exc
        trip = data["trip"]
        legs = [
            Leg(
                duration_s=self._seconds(leg["summary"]["time"]) or 0,
                distance_m=self._meters(leg["summary"]["length"]) or 0,
            )
            for leg in trip["legs"]
        ]
        return Route(
            duration_s=sum(leg.duration_s for leg in legs),
            distance_m=sum(leg.distance_m for leg in legs),
            legs=legs,
            geometry=polyline.join([leg["shape"] for leg in trip["legs"]]),
        )

    async def status(self) -> dict[str, Any]:
        try:
            response = await self.http.get(f"{self.base_url}/status")
        except httpx.HTTPError as exc:
            raise RoutingUnavailable() from exc
        if response.status_code != 200:
            raise RoutingUnavailable()
        result: dict[str, Any] = response.json()
        return result
