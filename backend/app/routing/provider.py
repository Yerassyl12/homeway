"""Интерфейс расчёта маршрутов для других модулей (dispatch, staff-link, archive).

Модули зовут только RoutingProvider и не знают, кто считает (Valhalla, тестовый провайдер).
Перекрытия дорог провайдер получает при создании: их подставляет get_routing() из deps.py.
"""

from dataclasses import dataclass, field
from typing import Protocol

from fastapi import status

from app.core.errors import DomainError
from app.geo.schemas import Point

# Кольцо многоугольника перекрытия: [(lon, lat), …], первая точка = последняя.
Ring = list[tuple[float, float]]


@dataclass(frozen=True)
class Matrix:
    """durations_s[i][j] / distances_m[i][j] — из sources[i] в targets[j]; None — не доехать."""

    durations_s: list[list[int | None]]
    distances_m: list[list[int | None]]


@dataclass(frozen=True)
class Leg:
    duration_s: int
    distance_m: int


@dataclass(frozen=True)
class Route:
    duration_s: int
    distance_m: int
    legs: list[Leg] = field(default_factory=list)
    # Линия маршрута в формате polyline6 (Google polyline с точностью 1e-6) — для карты.
    geometry: str = ""


class RoutingProvider(Protocol):
    async def matrix(self, sources: list[Point], targets: list[Point]) -> Matrix: ...

    async def route(self, points: list[Point]) -> Route: ...


class RoutingUnavailable(DomainError):
    def __init__(self) -> None:
        super().__init__(
            "routing_unavailable",
            "Сервер маршрутов недоступен. Расчёт невозможен — попробуйте позже "
            "или проверьте сервис routing",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class UnreachablePoint(DomainError):
    def __init__(self, index: int) -> None:
        super().__init__(
            "unreachable_point",
            f"Точка №{index + 1} слишком далеко от дороги — поправьте её на карте",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details={"index": index},
        )
