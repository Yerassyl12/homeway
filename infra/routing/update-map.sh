#!/usr/bin/env bash
# Скачать свежую карту Казахстана (OpenStreetMap, Geofabrik), обрезать до Алматы с пригородами
# и пересобрать тайлы Valhalla. Запускать при первой установке и раз в неделю.
#
#   ./infra/routing/update-map.sh
#
# Данные лежат в infra/routing/data/ (не в git). После скрипта сервис routing перезапускается сам.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DATA="$HERE/data"
SRC_URL="https://download.geofabrik.de/asia/kazakhstan-latest.osm.pbf"
# Зона обслуживания из backend (lat 43.05–43.55, lon 76.55–77.35) + ~10 км запаса.
BBOX="76.43,42.96,77.47,43.64"   # min_lon,min_lat,max_lon,max_lat
COMPOSE="docker compose -f $HERE/../docker-compose.yml --env-file $HERE/../../.env"

mkdir -p "$DATA/source" "$DATA/valhalla"

echo "1/4 Скачиваю карту Казахстана…"
curl -fL --retry 3 -o "$DATA/source/kazakhstan.osm.pbf.part" "$SRC_URL"
mv "$DATA/source/kazakhstan.osm.pbf.part" "$DATA/source/kazakhstan.osm.pbf"

echo "2/4 Обрезаю до Алматы ($BBOX)…"
docker build -q -t homeway-osmium -f "$HERE/osmium.Dockerfile" "$HERE" >/dev/null
docker run --rm -v "$DATA:/data" homeway-osmium \
  extract --bbox "$BBOX" --strategy complete_ways --overwrite \
  -o /data/valhalla/almaty.osm.pbf /data/source/kazakhstan.osm.pbf

echo "3/4 Записываю дату карты…"
docker run --rm -v "$DATA:/data" homeway-osmium fileinfo -e -g header.option.osmosis_replication_timestamp \
  /data/source/kazakhstan.osm.pbf > "$DATA/valhalla/map_date.txt" 2>/dev/null \
  || date -u +%Y-%m-%dT%H:%M:%SZ > "$DATA/valhalla/map_date.txt"
echo "   карта от: $(cat "$DATA/valhalla/map_date.txt")"

echo "4/4 Пересобираю тайлы Valhalla (несколько минут)…"
$COMPOSE up -d --force-recreate routing
# При первом запуске образ сам создаёт valhalla.json — ждём его и накладываем наши лимиты.
for _ in $(seq 1 120); do [ -f "$DATA/valhalla/valhalla.json" ] && break; sleep 2; done
python3 "$HERE/patch-config.py" "$DATA/valhalla/valhalla.json" "$HERE/valhalla-overrides.json"
$COMPOSE restart routing >/dev/null
echo "Жду, пока сервер маршрутов поднимется…"
for _ in $(seq 1 600); do curl -fs localhost:${ROUTING_PORT:-8002}/status >/dev/null && break; sleep 3; done
curl -fs localhost:${ROUTING_PORT:-8002}/status >/dev/null && echo "Готово: http://localhost:${ROUTING_PORT:-8002}/status" \
  || { echo "Сервер не ответил за 30 минут. Логи: $COMPOSE logs routing"; exit 1; }
