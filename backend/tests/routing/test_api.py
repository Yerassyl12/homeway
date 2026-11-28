from collections.abc import Callable
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.identity.models import Role
from app.routing.closures_service import active_rings
from app.routing.deps import get_routing
from app.routing.fake import FakeProvider
from app.routing.provider import RoutingUnavailable
from tests.conftest import LoginAs

A = {"lat": 43.2389, "lon": 76.8897}
B = {"lat": 43.2205, "lon": 76.9622}
CLOSURE = {"center": {"lat": 43.235, "lon": 76.92}, "radius_m": 80, "reason": " ДТП "}


@pytest.fixture
def fake_routing(app: FastAPI) -> Callable[[], None]:
    async def override(db: Annotated[AsyncSession, Depends(get_db)]) -> FakeProvider:
        return FakeProvider(closures=await active_rings(db))

    app.dependency_overrides[get_routing] = override
    return lambda: None


class DownProvider(FakeProvider):
    async def status(self) -> dict[str, object]:
        raise RoutingUnavailable()

    async def route(self, points: object) -> object:  # type: ignore[override]
        raise RoutingUnavailable()


@pytest.mark.usefixtures("fake_routing")
async def test_closure_lifecycle_and_route(client: AsyncClient, login_as: LoginAs) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN, full_name="Диспетчер")

    created = await client.post("/api/v1/road-closures", headers=h, json=CLOSURE)
    assert created.status_code == 201, created.text
    closure = created.json()
    assert closure["reason"] == "ДТП" and closure["active"] is True
    assert closure["ends_at"] is not None  # по умолчанию «до утра»
    assert closure["created_by_name"] == "Диспетчер"

    status = await client.get("/api/v1/routing/status", headers=h)
    assert status.json() == {
        "available": True,
        "version": "fake",
        "map_date": status.json()["map_date"],
        "active_closures": 1,
    }
    assert status.json()["map_date"]

    r = await client.post("/api/v1/routing/route", headers=h, json={"points": [A, B, A]})
    assert r.status_code == 200
    body = r.json()
    assert len(body["legs"]) == 2 and body["distance_m"] == sum(
        leg["distance_m"] for leg in body["legs"]
    )
    assert body["closures_considered"] == 1

    ended = await client.post(f"/api/v1/road-closures/{closure['id']}/end", headers=h)
    assert ended.json()["active"] is False and ended.json()["ended_at"]
    active = await client.get("/api/v1/road-closures", headers=h)
    past = await client.get("/api/v1/road-closures", headers=h, params={"state": "past"})
    assert active.json() == [] and [c["id"] for c in past.json()] == [closure["id"]]
    again = await client.post("/api/v1/routing/route", headers=h, json={"points": [A, B]})
    assert again.json()["closures_considered"] == 0


@pytest.mark.usefixtures("fake_routing")
async def test_validation(client: AsyncClient, login_as: LoginAs) -> None:
    _, h = await login_as(Role.COMPANY_ADMIN)

    for bad in (
        {**CLOSURE, "radius_m": 10},
        {**CLOSURE, "radius_m": 301},
        {**CLOSURE, "reason": " "},
    ):
        assert (await client.post("/api/v1/road-closures", headers=h, json=bad)).status_code == 422
    no_date = await client.post(
        "/api/v1/road-closures", headers=h, json={**CLOSURE, "until": "date"}
    )
    assert no_date.json()["error"]["code"] == "invalid_ends_at"
    forever = await client.post(
        "/api/v1/road-closures", headers=h, json={**CLOSURE, "until": "forever"}
    )
    assert forever.json()["ends_at"] is None
    one = await client.post("/api/v1/routing/route", headers=h, json={"points": [A]})
    assert one.status_code == 422
    many = await client.post("/api/v1/routing/route", headers=h, json={"points": [A] * 11})
    assert many.status_code == 422
    missing = await client.post(
        "/api/v1/road-closures/00000000-0000-0000-0000-000000000000/end", headers=h
    )
    assert missing.status_code == 404


async def test_routing_server_down(app: FastAPI, client: AsyncClient, login_as: LoginAs) -> None:
    app.dependency_overrides[get_routing] = lambda: DownProvider()
    _, h = await login_as(Role.COMPANY_ADMIN)

    status = await client.get("/api/v1/routing/status", headers=h)
    route = await client.post("/api/v1/routing/route", headers=h, json={"points": [A, B]})

    assert status.json()["available"] is False
    assert route.status_code == 503
    assert route.json()["error"]["code"] == "routing_unavailable"


@pytest.mark.usefixtures("fake_routing")
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/api/v1/routing/status", None),
        ("post", "/api/v1/routing/route", {"points": [A, B]}),
        ("get", "/api/v1/road-closures", None),
        ("post", "/api/v1/road-closures", CLOSURE),
        ("post", "/api/v1/road-closures/00000000-0000-0000-0000-000000000000/end", None),
    ],
)
async def test_only_company_admin(
    client: AsyncClient, login_as: LoginAs, method: str, path: str, body: object
) -> None:
    for role in (Role.VENUE_ADMIN, Role.DRIVER):
        _, h = await login_as(role)
        assert (await client.request(method, path, headers=h, json=body)).status_code == 403
    assert (await client.request(method, path, json=body)).status_code == 401
