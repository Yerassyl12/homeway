"""Разбор того, что админ вставил в поле «Ссылка 2GIS или координаты».

Форматы (проверены на настоящих ссылках «Поделиться», 2026-11-28):
- координаты «43.262281, 76.922389» (порядок lat, lon или lon, lat — в Алматы их не спутать);
- длинная ссылка 2GIS: https://2gis.kz/almaty/geo/<id>/76.922389,43.262281?m=76.928,43.263/16
  В пути — точка самого объекта (lon,lat). В параметре m= — только центр карты на экране,
  он бывает в сотнях метров от объекта: берём его, только если другого нет (approximate);
- короткая ссылка https://go.2gis.com/6Vpix отвечает редиректом (307) на длинную. Раскрываем
  редирект, но страницу не читаем: это не скрейпинг, а то же, что делает браузер.
"""

import re
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from fastapi import status

from app.core.config import get_settings
from app.core.errors import DomainError
from app.geo.schemas import LocationSource, ParsedLocation, Point

MAX_REDIRECTS = 3
HTTP_TIMEOUT_S = 3.0

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_NUM = r"[-+]?\d{1,3}(?:\.\d+)?"
_COORDS_RE = re.compile(rf"^\s*({_NUM})\s*[,;\s]\s*({_NUM})\s*$")
_PATH_COORDS_RE = re.compile(rf"/({_NUM}),({_NUM})(?=/|$)")
_TWOGIS_HOST_RE = re.compile(r"(^|\.)2gis\.[a-z]{2,6}$")
# Короткие ссылки «Поделиться». Только их сервер открывает (страницы 2GIS — никогда).
SHORT_LINK_HOSTS = frozenset({"go.2gis.com"})

NOT_FOUND_MESSAGE = (
    "Не удалось найти точку. Вставьте ссылку из 2GIS («Поделиться») или координаты, "
    "либо поставьте точку на карте вручную"
)


def location_not_found() -> DomainError:
    return DomainError(
        "location_not_found",
        NOT_FOUND_MESSAGE,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def outside_service_area() -> DomainError:
    return DomainError(
        "point_outside_service_area",
        "Точка вне зоны обслуживания (Алматы и пригороды). Проверьте адрес",
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def in_service_area(lat: float, lon: float) -> bool:
    s = get_settings()
    return (
        s.service_area_min_lat <= lat <= s.service_area_max_lat
        and s.service_area_min_lon <= lon <= s.service_area_max_lon
    )


def ensure_in_service_area(point: Point) -> Point:
    if not in_service_area(point.lat, point.lon):
        raise outside_service_area()
    return point


def rounded(point: Point | None) -> dict[str, float] | None:
    """Точка для журнала событий: ~100 м, без точного адреса человека."""
    if point is None:
        return None
    return {"lat": round(point.lat, 3), "lon": round(point.lon, 3)}


def is_twogis_host(host: str | None) -> bool:
    return host is not None and _TWOGIS_HOST_RE.search(host.lower()) is not None


def _orient(a: float, b: float) -> tuple[float, float] | None:
    """Пара чисел → (lat, lon) в зоне обслуживания, в любом порядке."""
    if in_service_area(a, b):
        return a, b
    if in_service_area(b, a):
        return b, a
    return None


def parse_coordinates(text: str) -> ParsedLocation | None:
    match = _COORDS_RE.match(text)
    if not match:
        return None
    pair = _orient(float(match.group(1)), float(match.group(2)))
    if pair is None:
        raise outside_service_area()
    return ParsedLocation(lat=pair[0], lon=pair[1], source=LocationSource.COORDINATES)


def parse_twogis_url(url: str) -> ParsedLocation | None:
    """Координаты из длинной ссылки 2GIS или None, если их там нет."""
    parts = urlsplit(url)
    # 2GIS пишет lon,lat. Берём последнюю пару в пути — это сам объект.
    path_pairs = _PATH_COORDS_RE.findall(parts.path)
    candidates: list[tuple[str, str, bool]] = [(lon, lat, False) for lon, lat in path_pairs[-1:]]
    for m in parse_qs(parts.query).get("m", []):
        lon_lat = m.split("/")[0].split(",")
        if len(lon_lat) == 2:
            candidates.append((lon_lat[0], lon_lat[1], True))

    saw_coordinates = False
    for lon_s, lat_s, approximate in candidates:
        try:
            lon, lat = float(lon_s), float(lat_s)
        except ValueError:
            continue
        saw_coordinates = True
        if in_service_area(lat, lon):
            return ParsedLocation(
                lat=lat,
                lon=lon,
                source=LocationSource.TWOGIS_LINK,
                link=url,
                approximate=approximate,
            )
    if saw_coordinates:
        raise outside_service_area()
    return None


async def resolve_short_link(url: str, http: httpx.AsyncClient) -> str:
    """Проходит редиректы короткой ссылки, не выходя за домены 2GIS. Тело не читает."""
    current = url
    for _ in range(MAX_REDIRECTS):
        try:
            request = http.build_request("GET", current)
            response = await http.send(request, follow_redirects=False, stream=True)
            await response.aclose()
        except httpx.HTTPError as exc:
            raise DomainError(
                "link_unavailable",
                "Не удалось открыть ссылку 2GIS. Поставьте точку на карте вручную",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc
        location: str | None = response.headers.get("location")
        if not response.is_redirect or not location:
            return current
        nxt: str = urljoin(current, location)
        if not is_twogis_host(urlsplit(nxt).hostname):
            raise location_not_found()
        current = nxt
        if parse_twogis_url(current) is not None:
            return current
    return current


async def parse_location(text: str, http: httpx.AsyncClient) -> ParsedLocation:
    text = text.strip()
    coords = parse_coordinates(text)
    if coords is not None:
        return coords

    url_match = _URL_RE.search(text)
    if url_match is None:
        raise location_not_found()
    url = url_match.group(0).rstrip(".,;)»\"'")
    if not is_twogis_host(urlsplit(url).hostname):
        raise location_not_found()

    parsed = parse_twogis_url(url)
    if parsed is None and urlsplit(url).hostname in SHORT_LINK_HOSTS:
        resolved = await resolve_short_link(url, http)
        parsed = parse_twogis_url(resolved)
    if parsed is None:
        raise location_not_found()
    return parsed
