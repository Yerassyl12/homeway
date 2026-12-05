"""Разбор ссылок 2GIS и координат. Сеть подменяется: тесты не ходят в интернет.

Ссылки — настоящие ссылки «Поделиться» из 2GIS (присланы 2026-11-28) и их редиректы.
"""

from collections.abc import Callable

import httpx
import pytest
from httpx import AsyncClient

from app.core.errors import DomainError
from app.geo.router import get_http_client
from app.geo.schemas import LocationSource, Point
from app.geo.service import ensure_in_service_area, parse_location, rounded
from app.identity.models import Role
from tests.conftest import LoginAs

REDIRECTS = {
    "https://go.2gis.com/6Vpix": "https://2gis.kz/almaty/geo/9430047375177179/76.922389,43.262281"
    "?m=76.928224,43.26326/16.64&immersive=on",
    "https://go.2gis.com/RRbPt": "https://2gis.kz/almaty/geo/9430047375177470/76.924711,43.252993"
    "?m=76.931126,43.255973/14.88&immersive=on",
    "https://go.2gis.com/GU5VH": "https://2gis.kz/almaty/geo/9430047374986859/76.948839,43.261356"
    "?m=76.931126,43.255973/14.88&immersive=on",
}


def fake_2gis(
    redirects: dict[str, str] | None = None, *, calls: list[str] | None = None
) -> httpx.AsyncClient:
    table = REDIRECTS if redirects is None else redirects

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls.append(url)
        if url in table:
            return httpx.Response(307, headers={"location": table[url]})
        return httpx.Response(200, text="<html>страница не должна читаться</html>")

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    ("link", "lat", "lon"),
    [
        ("https://go.2gis.com/6Vpix", 43.262281, 76.922389),
        ("https://go.2gis.com/RRbPt", 43.252993, 76.924711),
        ("https://go.2gis.com/GU5VH", 43.261356, 76.948839),
    ],
)
async def test_real_short_links_resolve_to_the_object_not_the_map_center(
    link: str, lat: float, lon: float
) -> None:
    async with fake_2gis() as http:
        loc = await parse_location(link, http)

    assert (loc.lat, loc.lon) == (lat, lon)
    assert loc.source == LocationSource.TWOGIS_LINK
    assert loc.approximate is False
    assert loc.link == REDIRECTS[link]


async def test_link_inside_a_shared_message() -> None:
    async with fake_2gis() as http:
        loc = await parse_location("Мой дом: https://go.2gis.com/GU5VH, 3 подъезд", http)

    assert (loc.lat, loc.lon) == (43.261356, 76.948839)


async def test_long_link_is_parsed_without_network() -> None:
    calls: list[str] = []
    async with fake_2gis(calls=calls) as http:
        loc = await parse_location(REDIRECTS["https://go.2gis.com/6Vpix"], http)

    assert (loc.lat, loc.lon) == (43.262281, 76.922389)
    assert calls == []


async def test_only_map_center_is_marked_approximate() -> None:
    async with fake_2gis() as http:
        loc = await parse_location("https://2gis.kz/almaty?m=76.93,43.25/15", http)

    assert (loc.lat, loc.lon) == (43.25, 76.93)
    assert loc.approximate is True


@pytest.mark.parametrize(
    "text",
    ["43.262281, 76.922389", "76.922389, 43.262281", "43.262281 76.922389", "43.262281;76.922389"],
)
async def test_coordinates_in_any_order(text: str) -> None:
    async with fake_2gis() as http:
        loc = await parse_location(text, http)

    assert (loc.lat, loc.lon) == (43.262281, 76.922389)
    assert loc.source == LocationSource.COORDINATES


@pytest.mark.parametrize(
    "text",
    [
        "51.128, 71.430",  # Астана
        "https://2gis.kz/astana/geo/1/71.430,51.128",
    ],
)
async def test_points_outside_almaty_are_rejected(text: str) -> None:
    async with fake_2gis() as http:
        with pytest.raises(DomainError) as exc:
            await parse_location(text, http)

    assert exc.value.code == "point_outside_service_area"


@pytest.mark.parametrize(
    "text",
    [
        "Абая 10",
        "https://example.com/76.92,43.26",
        "https://2gis.kz/almaty/firm/70000001",
        "https://go.2gis.com/unknown",
    ],
)
async def test_unrecognized_input_asks_for_a_manual_pin(text: str) -> None:
    async with fake_2gis() as http:
        with pytest.raises(DomainError) as exc:
            await parse_location(text, http)

    assert exc.value.code == "location_not_found"
    assert "вручную" in exc.value.message


async def test_pages_of_2gis_are_never_fetched() -> None:
    calls: list[str] = []
    async with fake_2gis(calls=calls) as http:
        with pytest.raises(DomainError):
            await parse_location("https://2gis.kz/almaty/firm/70000001", http)

    assert calls == []


async def test_redirect_to_a_foreign_domain_is_not_followed() -> None:
    calls: list[str] = []
    evil = {"https://go.2gis.com/x": "https://evil.example/76.92,43.26"}
    async with fake_2gis(evil, calls=calls) as http:
        with pytest.raises(DomainError) as exc:
            await parse_location("https://go.2gis.com/x", http)

    assert exc.value.code == "location_not_found"
    assert calls == ["https://go.2gis.com/x"]


async def test_redirect_chain_is_limited() -> None:
    loop = {
        "https://go.2gis.com/a": "https://go.2gis.com/b",
        "https://go.2gis.com/b": "https://go.2gis.com/a",
    }
    calls: list[str] = []
    async with fake_2gis(loop, calls=calls) as http:
        with pytest.raises(DomainError):
            await parse_location("https://go.2gis.com/a", http)

    assert len(calls) == 3


async def test_network_failure_gives_a_clear_error() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as http:
        with pytest.raises(DomainError) as exc:
            await parse_location("https://go.2gis.com/6Vpix", http)

    assert exc.value.code == "link_unavailable"


def test_service_area_and_rounding() -> None:
    assert ensure_in_service_area(Point(lat=43.26, lon=76.92)).lat == 43.26
    with pytest.raises(DomainError):
        ensure_in_service_area(Point(lat=76.92, lon=43.26))
    assert rounded(Point(lat=43.262281, lon=76.922389)) == {"lat": 43.262, "lon": 76.922}
    assert rounded(None) is None


# --- API ---------------------------------------------------------------------------------


@pytest.fixture
def use_fake_2gis(app: object) -> Callable[[], None]:
    async def override() -> object:
        async with fake_2gis() as http:
            yield http

    app.dependency_overrides[get_http_client] = override  # type: ignore[attr-defined]
    return lambda: None


@pytest.mark.usefixtures("use_fake_2gis")
@pytest.mark.parametrize("role", [Role.COMPANY_ADMIN, Role.VENUE_ADMIN])
async def test_api_parses_for_admins(client: AsyncClient, login_as: LoginAs, role: Role) -> None:
    _, headers = await login_as(role)

    r = await client.post(
        "/api/v1/geo/parse", headers=headers, json={"text": "https://go.2gis.com/6Vpix"}
    )

    assert r.status_code == 200
    assert r.json() == {
        "lat": 43.262281,
        "lon": 76.922389,
        "source": "2gis_link",
        "link": REDIRECTS["https://go.2gis.com/6Vpix"],
        "approximate": False,
    }


@pytest.mark.usefixtures("use_fake_2gis")
async def test_api_errors_and_permissions(client: AsyncClient, login_as: LoginAs) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    _, driver = await login_as(Role.DRIVER)

    bad = await client.post("/api/v1/geo/parse", headers=admin, json={"text": "Абая 10"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "location_not_found"

    # Водитель тоже вводит адрес — свой дом (решено 2026-12-05)
    allowed = await client.post("/api/v1/geo/parse", headers=driver, json={"text": "43.2,76.9"})
    assert allowed.status_code == 200
    anon = await client.post("/api/v1/geo/parse", json={"text": "43.2,76.9"})
    assert anon.status_code == 401


# --- CLI ---------------------------------------------------------------------------------


def test_cli_prints_point(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app import cli
    from app.geo.schemas import ParsedLocation

    async def fake(text: str, http: object) -> ParsedLocation:
        if text == "bad":
            raise DomainError("location_not_found", "нет точки")
        return ParsedLocation(
            lat=43.25,
            lon=76.93,
            source=LocationSource.TWOGIS_LINK,
            link="https://2gis.kz/x",
            approximate=True,
        )

    monkeypatch.setattr(cli, "parse_location", fake)

    assert cli.main(["parse-location", "https://go.2gis.com/x"]) == 0
    out = capsys.readouterr().out
    assert "43.250000, 76.930000" in out and "примерно" in out and "https://2gis.kz/x" in out
    assert cli.main(["parse-location", "bad"]) == 1
