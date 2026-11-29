"""Проверки на настоящем сервере маршрутов. Запуск: uv run pytest -m valhalla tests/routing

Пропускаются, если сервис routing не запущен (обычный `pytest` их тоже пропустит).
"""

import asyncio
import random
import time
from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import get_settings
from app.geo.schemas import Point
from app.routing import polyline
from app.routing.provider import UnreachablePoint
from app.routing.valhalla import ValhallaProvider

pytestmark = pytest.mark.valhalla

# пр. Абая / ул. Розыбакиева → микрорайон «Самал-2»: через центр города.
A = Point(lat=43.2389, lon=76.8897)
B = Point(lat=43.2335, lon=76.9562)


def _server_up() -> bool:
    try:
        return httpx.get(f"{get_settings().routing_url}/status", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


if not _server_up():
    pytest.skip("сервер маршрутов не запущен", allow_module_level=True)


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=120) as client:
        yield client


def make(http: httpx.AsyncClient, closures: list[list[tuple[float, float]]] | None = None):  # type: ignore[no-untyped-def]
    return ValhallaProvider(http, base_url=get_settings().routing_url, closures=closures)


def circle(p: tuple[float, float], radius_m: float) -> list[tuple[float, float]]:
    import math

    lat, lon = p
    ring = []
    for i in range(17):
        a = 2 * math.pi * i / 16
        ring.append(
            (
                lon + radius_m / (111_320 * math.cos(math.radians(lat))) * math.sin(a),
                lat + radius_m / 111_320 * math.cos(a),
            )
        )
    return ring


async def test_known_pair_is_plausible(http: httpx.AsyncClient) -> None:
    route = await make(http).route([A, B])

    # По прямой ≈ 5,4 км; по дорогам Алматы — 6–10 км, ночью 8–20 минут.
    assert 6_000 < route.distance_m < 10_000
    assert 6 * 60 < route.duration_s < 20 * 60
    assert len(polyline.decode(route.geometry)) > 10


async def test_closure_on_the_path_makes_route_and_matrix_longer(http: httpx.AsyncClient) -> None:
    plain = await make(http).route([A, B])
    shape = polyline.decode(plain.geometry)
    block = [circle(shape[len(shape) // 2], 80)]

    detour = await make(http, block).route([A, B])
    m_plain = await make(http).matrix([A], [B])
    m_block = await make(http, block).matrix([A], [B])

    assert detour.distance_m != plain.distance_m or detour.duration_s > plain.duration_s
    assert (m_block.durations_s[0][0] or 0) > (m_plain.durations_s[0][0] or 0)


async def test_point_in_the_mountains_is_unreachable(http: httpx.AsyncClient) -> None:
    peak = Point(lat=43.06, lon=77.05)  # горы южнее города, дорог нет

    with pytest.raises(UnreachablePoint) as exc:
        await make(http).route([A, peak])

    assert exc.value.details == {"index": 1}


async def test_speed_of_a_realistic_night(http: httpx.AsyncClient) -> None:
    """Ночь: 40 заведений × 10 адресов, 170 водителей — матрицы, которые нужны распределению.

    Полная матрица «каждый с каждым» 500×500 не нужна и на Mac занимает ~50 с (см. plan.md).
    """
    rnd = random.Random(11)

    def pt() -> Point:
        return Point(lat=rnd.uniform(43.17, 43.33), lon=rnd.uniform(76.80, 77.02))

    venues = [pt() for _ in range(40)]
    drivers = [pt() for _ in range(170)]
    homes = {v: [pt() for _ in range(10)] for v in range(40)}
    all_homes = [h for hs in homes.values() for h in hs]
    provider = make(http)

    started = time.perf_counter()
    results = await asyncio.gather(
        provider.matrix(all_homes, venues),
        provider.matrix(drivers, venues),
        provider.matrix(venues, drivers),
        *(provider.matrix([venues[v], *hs], hs) for v, hs in homes.items()),
    )
    to_venue = results[0]
    night_s = time.perf_counter() - started
    started = time.perf_counter()
    await provider.route([A, *all_homes[:5], B])
    route_s = time.perf_counter() - started

    filled = sum(v is not None for row in to_venue.durations_s for v in row)
    print(f"\nночь (34 000 пар): {night_s:.1f} с; маршрут из 7 точек: {route_s:.2f} с")
    assert night_s < 20
    assert route_s < 0.5
    assert filled > 0.9 * 400 * 40  # случайные точки иногда попадают туда, куда не подъехать
