"""Проверка сервера маршрутов (задача 1 модуля routing). Только стандартная библиотека.

    python3 infra/routing/bench.py [http://localhost:8002]

1. Маршрут А → Б без перекрытия и с перекрытием на его середине: путь должен стать длиннее.
2. То же для матрицы (sources_to_targets): учитывает ли она exclude_polygons.
3. Время матриц реальной ночи (≈34 000 пар) и маршрута из 7 точек.
"""

import json
import math
import random
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8002").rstrip("/")

# Две точки на разных концах города (проспект Абая ↔ район Орбиты), путь идёт через центр.
A = {"lat": 43.2389, "lon": 76.8897}
B = {"lat": 43.2205, "lon": 76.9622}


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        URL + path, json.dumps(body).encode(), {"content-type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def circle(lat: float, lon: float, radius_m: float, n: int = 16) -> list[list[float]]:
    """Кольцо [lon, lat] вокруг точки — как ST_Buffer, только грубо."""
    ring = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        dlat = radius_m / 111_320 * math.cos(a)
        dlon = radius_m / (111_320 * math.cos(math.radians(lat))) * math.sin(a)
        ring.append([lon + dlon, lat + dlat])
    return ring


def decode6(encoded: str) -> list[tuple[float, float]]:
    coords, index, lat, lon = [], 0, 0, 0
    while index < len(encoded):
        for i in range(2):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if i == 0:
                lat += delta
            else:
                lon += delta
        coords.append((lat / 1e6, lon / 1e6))
    return coords


def route(points: list[dict], exclude: list | None = None) -> dict:
    body: dict = {"locations": points, "costing": "auto", "units": "kilometers"}
    if exclude:
        body["exclude_polygons"] = exclude
    return post("/route", body)["trip"]


def matrix(sources: list[dict], targets: list[dict], exclude: list | None = None) -> dict:
    body: dict = {"sources": sources, "targets": targets, "costing": "auto", "units": "kilometers"}
    if exclude:
        body["exclude_polygons"] = exclude
    return post("/sources_to_targets", body)


def cell(m: dict, i: int, j: int) -> tuple[float, float]:
    """Время (с) и км из ответа матрицы — поддерживаем оба формата ответа."""
    if "sources_to_targets" in m:
        c = m["sources_to_targets"][i][j]
        return c["time"], c["distance"]
    return m["durations"][i][j], m["distances"][i][j]


print(f"Сервер: {URL}")
plain = route([A, B])
summary = plain["summary"]
print(f"\n1. Маршрут А→Б: {summary['time'] / 60:.1f} мин, {summary['length']:.2f} км")

shape = decode6(plain["legs"][0]["shape"])
mid_lat, mid_lon = shape[len(shape) // 2]
block = [circle(mid_lat, mid_lon, 60)]
detour = route([A, B], block)["summary"]
print(
    f"   с перекрытием 60 м в точке ({mid_lat:.5f}, {mid_lon:.5f}): "
    f"{detour['time'] / 60:.1f} мин, {detour['length']:.2f} км"
)
route_ok = detour["length"] > summary["length"] or detour["time"] > summary["time"]
print(f"   маршрут объезжает перекрытие: {'ДА' if route_ok else 'НЕТ'}")

m_plain = matrix([A], [B])
m_block = matrix([A], [B], block)
print(f"\n2. Формат ответа матрицы: ключи {sorted(m_plain)}")
t0, d0 = cell(m_plain, 0, 0)
t1, d1 = cell(m_block, 0, 0)
print(f"   матрица А→Б: {t0 / 60:.1f} мин, {d0:.2f} км; с перекрытием: {t1 / 60:.1f} мин, {d1:.2f} км")
matrix_ok = d1 > d0 or t1 > t0
print(f"   матрица учитывает перекрытие: {'ДА' if matrix_ok else 'НЕТ'}")

# Нагрузка реальной ночи: 40 заведений × 10 адресов, 170 водителей. Полная матрица «каждый с
# каждым» распределению не нужна (на Mac 500×500 ≈ 50 с).
rnd = random.Random(11)


def pt() -> dict:
    return {"lat": rnd.uniform(43.17, 43.33), "lon": rnd.uniform(76.80, 77.02)}


venues = [pt() for _ in range(40)]
drivers = [pt() for _ in range(170)]
homes = {v: [pt() for _ in range(10)] for v in range(40)}
all_homes = [h for hs in homes.values() for h in hs]


def blocks(sources: list, targets: list, size: int = 100) -> list:
    return [
        (sources[i : i + size], targets[j : j + size])
        for i in range(0, len(sources), size)
        for j in range(0, len(targets), size)
    ]


jobs = [([venues[v], *hs], hs) for v, hs in homes.items()]
jobs += blocks(all_homes, venues) + blocks(drivers, venues) + blocks(venues, drivers)
pairs = sum(len(s) * len(t) for s, t in jobs)


def safe(st: tuple) -> bool:
    try:
        matrix(*st)
        return True
    except urllib.error.HTTPError:
        return False  # точка в оторванной части сети — backend обрабатывает это сам


started = time.perf_counter()
with ThreadPoolExecutor(max_workers=8) as pool:
    ok = sum(pool.map(safe, jobs))
elapsed = time.perf_counter() - started
print(f"\n3. Ночь: {pairs} пар в {len(jobs)} запросах (8 параллельно): {elapsed:.1f} с")
print(f"   запросов с «оторванной» точкой: {len(jobs) - ok} (backend считает их без этой точки)")

seven = [A, *all_homes[:5], B]
started = time.perf_counter()
try:
    route(seven)
    print(f"   маршрут из 7 точек: {(time.perf_counter() - started) * 1000:.0f} мс")
except urllib.error.HTTPError:
    print("   маршрут из 7 случайных точек: одна из них оторвана от сети")
