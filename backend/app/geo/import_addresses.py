"""Загрузить адреса Алматы из карты OpenStreetMap в таблицу addresses (для поиска «Панфилова 26»).

Запуск (из backend/), после обновления карты маршрутов:
    uv run --with osmium python -m app.geo.import_addresses \\
        ../infra/routing/data/valhalla/almaty.osm.pbf
Старые адреса заменяются целиком. Около минуты.
"""

import asyncio
import sys
from typing import Any

from sqlalchemy import delete, insert

from app.core.db import SessionLocal
from app.geo.models import Address
from app.geo.search import number_key, street_key

STREETS = {
    "primary", "secondary", "tertiary", "residential", "unclassified", "living_street",
    "trunk", "pedestrian", "service",
}  # fmt: skip


def row(street: str, number: str | None, lat: float, lon: float) -> dict[str, Any] | None:
    key = street_key(street)
    if not key:
        return None
    return {
        "street": street[:200],
        "housenumber": number[:40] if number else None,
        "street_key": key[:200],
        "number_key": number_key(number)[:40] if number else None,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
    }


def collect(path: str) -> list[dict[str, Any]]:  # pragma: no cover — нужен osmium и файл карты
    import osmium  # type: ignore[import-not-found]  # только для загрузки, не для сервера

    rows: list[dict[str, Any] | None] = []
    for obj in osmium.FileProcessor(path).with_locations():
        t = obj.tags
        if obj.is_node():
            if "addr:housenumber" in t and "addr:street" in t:
                lat, lon = obj.location.lat, obj.location.lon
                rows.append(row(t["addr:street"], t["addr:housenumber"], lat, lon))
        elif obj.is_way():
            points = [(n.lat, n.lon) for n in obj.nodes if n.location.valid()]
            if not points:
                continue
            if "addr:housenumber" in t and "addr:street" in t:
                lat = sum(p[0] for p in points) / len(points)
                lon = sum(p[1] for p in points) / len(points)
                rows.append(row(t["addr:street"], t["addr:housenumber"], lat, lon))
            elif t.get("highway") in STREETS and "name" in t:
                mid = points[len(points) // 2]  # середина улицы — для «дом не найден»
                rows.append(row(t["name"], None, mid[0], mid[1]))
    return [r for r in rows if r]


async def save(rows: list[dict[str, Any]]) -> None:
    async with SessionLocal() as db:
        await db.execute(delete(Address))
        for i in range(0, len(rows), 5000):
            await db.execute(insert(Address), rows[i : i + 5000])
        await db.commit()


if __name__ == "__main__":  # pragma: no cover
    found = collect(sys.argv[1])
    asyncio.run(save(found))
    houses = sum(1 for r in found if r["housenumber"])
    print(f"Адресов с номером дома: {houses}, участков улиц: {len(found) - houses}")
