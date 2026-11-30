from collections.abc import Iterator

import pytest

from app.geo.schemas import Point
from app.routing import cache
from app.routing.cache import CachedRouting
from app.routing.fake import FakeProvider
from app.routing.provider import Matrix

P = [Point(lat=43.2 + i / 100, lon=76.9) for i in range(5)]


@pytest.fixture(autouse=True)
def empty_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


async def test_same_pairs_are_not_requested_twice_and_values_match() -> None:
    inner = FakeProvider()
    c = CachedRouting(inner)
    first = await c.matrix(P[:3], P)
    assert await CachedRouting(inner).matrix(P[:2], P[1:]) == await FakeProvider().matrix(
        P[:2], P[1:]
    )
    assert inner.calls == ["matrix"] and first == await FakeProvider().matrix(P[:3], P)
    assert await c.matrix(P, P) == await FakeProvider().matrix(P, P)
    assert inner.calls == ["matrix", "matrix"]
    assert (await c.route(P[:2])).distance_m > 0


async def test_new_closure_drops_the_cache() -> None:
    ring = [(76.9, 43.2), (76.91, 43.2), (76.91, 43.21), (76.9, 43.2)]
    for closures in ([], [ring], []):
        inner = FakeProvider(closures=closures)
        await CachedRouting(inner).matrix(P, P)
        assert inner.calls == ["matrix"]


async def test_closure_marked_while_waiting_does_not_poison_the_cache() -> None:
    class Slow(FakeProvider):
        async def matrix(self, s: list[Point], t: list[Point]) -> Matrix:
            await CachedRouting(FakeProvider(closures=[[(1.0, 1.0)]])).matrix(P[:1], P[:1])
            return Matrix([[111] * len(t) for _ in s], [[111] * len(t) for _ in s])

    await CachedRouting(Slow()).matrix(P[:2], P[:2])
    fresh = FakeProvider(closures=[[(1.0, 1.0)]])
    m = await CachedRouting(fresh).matrix(P[:2], P[:2])
    assert 111 not in m.durations_s[0] + m.durations_s[1]
