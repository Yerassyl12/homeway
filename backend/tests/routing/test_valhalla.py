"""ValhallaProvider на подменённом сервере: блоки матрицы, ошибки, маршрут, перекрытия."""

import json
from typing import Any

import httpx
import pytest

from app.geo.schemas import Point
from app.routing import polyline
from app.routing.fake import FakeProvider
from app.routing.provider import RoutingUnavailable, UnreachablePoint
from app.routing.valhalla import ValhallaProvider


def pts(n: int, offset: float = 0.0) -> list[Point]:
    return [Point(lat=43.2 + offset + i * 1e-4, lon=76.9 + i * 1e-4) for i in range(n)]


class FakeValhalla:
    """Матрица: время = 10*i + j по глобальным индексам (зашиты в lat/lon) — проверка сборки."""

    def __init__(self, *, flat: bool = False) -> None:
        self.flat = flat
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        self.requests.append({"path": request.url.path, **body})
        if request.url.path == "/sources_to_targets":

            def idx(loc: dict[str, float], base: float) -> int:
                return round((loc["lat"] - base) / 1e-4)

            src = [idx(s, 43.2) for s in body["sources"]]
            dst = [idx(t, 43.3) for t in body["targets"]]
            if self.flat:
                return httpx.Response(
                    200,
                    json={
                        "durations": [[10 * i + j for j in dst] for i in src],
                        "distances": [[(i + j) / 1000 for j in dst] for i in src],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "sources_to_targets": [
                        [{"time": 10 * i + j, "distance": (i + j) / 1000} for j in dst] for i in src
                    ]
                },
            )
        raise AssertionError(request.url.path)


def provider(handler: Any, **kwargs: Any) -> ValhallaProvider:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ValhallaProvider(http, base_url="http://valhalla", **kwargs)


@pytest.mark.parametrize("flat", [False, True])
async def test_big_matrix_is_assembled_from_blocks_in_order(flat: bool) -> None:
    fake = FakeValhalla(flat=flat)
    sources, targets = pts(250), pts(130, offset=0.1)

    m = await provider(fake).matrix(sources, targets)

    assert len(m.durations_s) == 250 and all(len(row) == 130 for row in m.durations_s)
    assert m.durations_s[0][0] == 0
    assert m.durations_s[249][129] == 10 * 249 + 129
    assert m.durations_s[137][101] == 10 * 137 + 101
    assert m.distances_m[200][120] == 320
    assert len(fake.requests) == 3 * 2  # блоки 100×100
    assert all(len(r["sources"]) <= 100 and len(r["targets"]) <= 100 for r in fake.requests)


async def test_factor_snapping_and_closures_go_into_every_request() -> None:
    fake = FakeValhalla()
    ring = [(76.9, 43.2), (76.91, 43.2), (76.91, 43.21), (76.9, 43.2)]

    m = await provider(fake, duration_factor=1.5, closures=[ring]).matrix(pts(2), pts(1, 0.1))

    assert m.durations_s == [[0], [15]]
    request = fake.requests[0]
    assert request["exclude_polygons"] == [[list(p) for p in ring]]
    assert request["sources"][0]["search_cutoff"] == 200
    assert request["costing"] == "auto"


async def test_empty_matrix_needs_no_server() -> None:
    m = await provider(FakeValhalla()).matrix([], pts(3))
    assert m.durations_s == []


async def test_unreachable_cells_become_none() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"sources_to_targets": [[{"time": None, "distance": None}]]}
        )

    m = await provider(handler).matrix(pts(1), pts(1, 0.1))

    assert m.durations_s == [[None]] and m.distances_m == [[None]]


async def test_point_far_from_road_is_reported_by_index() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/locate":
            return httpx.Response(200, json=[{"edges": [{"x": 1}]}, {"edges": None}, {"edges": []}])
        return httpx.Response(
            400, json={"error_code": 171, "error": "No suitable edges near location"}
        )

    with pytest.raises(UnreachablePoint) as exc:
        await provider(handler).route(pts(3))

    assert exc.value.details == {"index": 1}
    assert "№2" in exc.value.message

    with pytest.raises(UnreachablePoint):
        await provider(handler).matrix(pts(2), pts(1))


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(502, text="bad gateway"),
        httpx.Response(400, json={"error_code": 999, "error": "что-то иное"}),
    ],
)
async def test_server_errors_are_routing_unavailable(response: httpx.Response) -> None:
    with pytest.raises(RoutingUnavailable):
        await provider(lambda r: response).route(pts(2))


async def test_network_failure_is_routing_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    p = provider(boom)
    with pytest.raises(RoutingUnavailable) as exc:
        await p.matrix(pts(1), pts(1))
    assert exc.value.status_code == 503
    with pytest.raises(RoutingUnavailable):
        await p.status()


async def test_no_path_between_points() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error_code": 442, "error": "No path could be found"})

    with pytest.raises(UnreachablePoint):
        await provider(handler).route(pts(2))


async def test_route_legs_and_joined_geometry() -> None:
    a, b, c = (43.2, 76.9), (43.21, 76.91), (43.22, 76.95)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "trip": {
                    "legs": [
                        {
                            "summary": {"time": 100.4, "length": 1.2345},
                            "shape": polyline.encode([a, b]),
                        },
                        {
                            "summary": {"time": 200.0, "length": 3.0},
                            "shape": polyline.encode([b, c]),
                        },
                    ]
                }
            },
        )

    r = await provider(handler, duration_factor=1.1).route(pts(3))

    assert [(leg.duration_s, leg.distance_m) for leg in r.legs] == [(110, 1234), (220, 3000)]
    assert (r.duration_s, r.distance_m) == (330, 4234)
    assert polyline.decode(r.geometry) == [a, b, c]


async def test_status() -> None:
    p = provider(lambda r: httpx.Response(200, json={"version": "3.5.1"}))
    assert (await p.status())["version"] == "3.5.1"
    with pytest.raises(RoutingUnavailable):
        await provider(lambda r: httpx.Response(503)).status()


def test_polyline_roundtrip_and_reference_value() -> None:
    # Эталон из документации Valhalla/Google для precision 1e-6 не нужен: проверяем обратимость
    # и известную строку polyline5 ×10 (точка 38.5,-120.2 → "_izlhA~rlgdF").
    assert polyline.encode([(38.5, -120.2)]) == "_izlhA~rlgdF"
    coords = [(43.238949, 76.889709), (43.2621, 76.922389), (43.2, 77.0)]
    assert polyline.decode(polyline.encode(coords)) == coords
    assert polyline.join([]) == ""


async def test_fake_provider() -> None:
    fake = FakeProvider()
    a, b = Point(lat=43.26, lon=76.92), Point(lat=43.26, lon=76.93)

    m = await fake.matrix([a], [a, b])
    r = await fake.route([a, b, a])

    assert m.durations_s[0][0] == 0
    assert 1000 < (m.distances_m[0][1] or 0) < 1100  # 812 м × 1.3
    assert r.distance_m == 2 * (m.distances_m[0][1] or 0)
    assert fake.calls == ["matrix", "route"]


async def test_isolated_point_gives_none_cells_instead_of_breaking_the_matrix() -> None:
    """Valhalla отвечает 170 на весь блок, если хоть одна точка оторвана от сети."""
    bad_lat = 43.2002

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        locations = body["sources"] + body["targets"]
        if any(abs(loc["lat"] - bad_lat) < 1e-9 for loc in locations):
            return httpx.Response(
                400, json={"error_code": 170, "error": "Locations are in unconnected regions"}
            )
        return httpx.Response(
            200,
            json={
                "sources_to_targets": [
                    [{"time": 60, "distance": 1.0} for _ in body["targets"]]
                    for _ in body["sources"]
                ]
            },
        )

    sources = pts(3)  # lat 43.2000, 43.2001, 43.2002 ← третья оторвана
    targets = pts(2, offset=0.1)

    m = await provider(handler).matrix(sources, targets)

    assert m.durations_s == [[60, 60], [60, 60], [None, None]]
    assert m.distances_m[2] == [None, None]


async def test_isolated_point_in_route_is_reported_by_index() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/route" or any(
            abs(t["lat"] - 43.2001) < 1e-9 for t in body.get("targets", [])
        ):
            return httpx.Response(400, json={"error_code": 170, "error": "unconnected"})
        return httpx.Response(200, json={"sources_to_targets": [[{"time": 1, "distance": 0.1}]]})

    with pytest.raises(UnreachablePoint) as exc:
        await provider(handler).route(pts(3))

    assert exc.value.details == {"index": 1}
