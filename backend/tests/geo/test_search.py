"""Поиск по написанному адресу: разбор запроса, дом, улица, права."""

import pytest
from httpx import AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.geo.import_addresses import row
from app.geo.models import Address
from app.geo.search import number_key, split, street_key
from app.identity.models import Role
from tests.conftest import LoginAs


def test_split_and_keys() -> None:
    assert split("Панфилова 26") == ("панфилова", "26")
    assert split("ул. Панфилова, 120 б") == ("панфилова", "120б")
    assert split("проспект Абая 150/230") == ("абая", "150/230")
    assert split("мкр Самал-2, д. 58") == ("самал-2", "58")
    assert split("Панфилова") == ("панфилова", None)
    assert street_key("улица Ёлочная") == "елочная"
    assert number_key("26 А") == "26а"
    assert row("ул.", "1", 43.0, 76.0) is None  # без названия улицы — не адрес
    assert row("улица Абая", None, 43.0, 76.0)["number_key"] is None  # type: ignore[index]


@pytest.fixture
async def addresses(db: AsyncSession) -> None:
    rows = [
        row("улица Панфилова", "26", 43.2601, 76.9450),
        row("Панфилова", "26", 43.2602, 76.9451),  # тот же дом из второго источника
        row("улица Панфилова", None, 43.2550, 76.9440),
        row("улица Абая", "26", 43.2400, 76.9000),
        row("проспект Абая", None, 43.2405, 76.9100),
    ]
    await db.execute(insert(Address), rows)
    await db.flush()


@pytest.mark.usefixtures("addresses")
async def test_search_house_then_street(client: AsyncClient, login_as: LoginAs) -> None:
    for role in (Role.DRIVER, Role.VENUE_ADMIN, Role.COMPANY_ADMIN):
        _, h = await login_as(role)
        r = await client.get("/api/v1/geo/search", params={"q": "Панфилова 26"}, headers=h)
        assert r.status_code == 200, r.text
        (hit,) = r.json()  # один дом из двух источников — один вариант
        assert hit["exact"] is True and hit["label"] == "улица Панфилова, 26"
    none = await client.get("/api/v1/geo/search", params={"q": "Панфилова 999"}, headers=h)
    assert none.json() == [
        {"label": "улица Панфилова", "lat": 43.255, "lon": 76.944, "exact": False}
    ]
    short = await client.get("/api/v1/geo/search", params={"q": "ул 5"}, headers=h)
    assert short.json() == []
    assert (await client.get("/api/v1/geo/search", params={"q": "Абая"})).status_code == 401
