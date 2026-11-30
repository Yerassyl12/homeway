"""Кэш матриц в памяти процесса: рекомендации спрашивают те же пары, что и построение плана.

Ключ включает перекрытия и коэффициент времени: отметили или сняли перекрытие — считаем заново.
После перезапуска сервера кэш пуст: первый расчёт дольше, результат тот же.
"""

from typing import Any

from app.geo.schemas import Point
from app.routing.provider import Matrix, Route, RoutingProvider

LIMIT = 500_000  # пар; одна ночь — около 40 тысяч
Pair = tuple[float, float, float, float]

_scope: Any = None
_cells: dict[Pair, tuple[int | None, int | None]] = {}


def clear() -> None:
    global _scope
    _scope = None
    _cells.clear()


class CachedRouting:
    def __init__(self, inner: RoutingProvider) -> None:
        self.inner = inner
        self.scope = (
            type(inner).__name__,
            getattr(inner, "base_url", ""),
            getattr(inner, "duration_factor", 1.0),
            tuple(sorted(map(tuple, getattr(inner, "closures", [])))),
        )

    async def matrix(self, sources: list[Point], targets: list[Point]) -> Matrix:
        global _scope
        if _scope != self.scope or len(_cells) > LIMIT:
            _cells.clear()
            _scope = self.scope

        def key(a: Point, b: Point) -> Pair:
            return (a.lat, a.lon, b.lat, b.lon)

        found = {k: _cells[k] for a in sources for b in targets if (k := key(a, b)) in _cells}
        rows = [a for a in sources if any(key(a, b) not in found for b in targets)]
        cols = [b for b in targets if any(key(a, b) not in found for a in rows)]
        if rows:
            m = await self.inner.matrix(rows, cols)
            for i, a in enumerate(rows):
                for j, b in enumerate(cols):
                    found[key(a, b)] = (m.durations_s[i][j], m.distances_m[i][j])
            if _scope == self.scope:  # пока ждали ответ, перекрытия могли измениться
                _cells.update(found)
        cells = [[found[key(a, b)] for b in targets] for a in sources]
        return Matrix(
            durations_s=[[c[0] for c in row] for row in cells],
            distances_m=[[c[1] for c in row] for row in cells],
        )

    async def route(self, points: list[Point]) -> Route:
        return await self.inner.route(points)
