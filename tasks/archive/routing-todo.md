# TODO: routing

Plan: [plan.md](routing-plan.md) · Spec: [SPEC-routing.md](../../docs/specs/SPEC-routing.md)

Общая проверка backend: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`
Общая проверка web: `cd web && npm test && npm run lint && npm run typecheck && npm run build`

---

## Phase 1: Сервер маршрутов

### - [x] Task 1: Valhalla в Docker с картой Алматы + проверка

**Description:**
- Сервис `routing` в `infra/docker-compose.yml`: `ghcr.io/valhalla/valhalla-scripted`, порт 8002, данные в `infra/routing/data/` (в `.gitignore`).
- Скрипт `infra/routing/update-map.sh`:
  - скачать Казахстан с Geofabrik;
  - обрезать `osmium extract` (в контейнере) до прямоугольника Алматы + 10 км;
  - пересобрать тайлы;
  - записать дату карты.
- Поднятые лимиты: `max_matrix_location_pairs`, `max_exclude_polygons_length`.

Затем **проверка**:
1. Маршрут и матрица отвечают.
2. Перекрытие (`exclude_polygons`) удлиняет **маршрут** через перекрытую улицу.
3. Проверяем, удлиняет ли оно и **матрицу**.
4. Замер матрицы 500×500 (блоками) на случайных точках Алматы.

Итог записать в `plan.md` («Отклонения» / решения).

**Acceptance criteria:**
- [x] `./infra/routing/update-map.sh && docker compose up -d routing` с нуля → `curl localhost:8002/status` отвечает; сборка < 15 минут
- [x] Записано: работает ли `exclude_polygons` в матрице, и какой путь выбран для Task 3
- [x] Записано время матрицы (реальная ночь и 500×500) и маршрута из 7 точек

**Verification:** curl-запросы `/route` и `/sources_to_targets` с перекрытием и без; скрипт замера в `infra/routing/bench.py`

**Dependencies:** нет

**Files:** `infra/docker-compose.yml`, `infra/routing/{update-map.sh,valhalla-overrides.json,bench.py,README.md}`, `.gitignore`

**Scope:** M

---

## Checkpoint A
- [x] Сервер маршрутов отвечает; решение по перекрытиям в матрице принято и записано

---

## Phase 2: Backend

### - [x] Task 2: `RoutingProvider`: матрица и маршрут через Valhalla

**Description:**
- `app/routing/provider.py`:
  - типы `Point`, `Matrix`, `Route`, `Leg`;
  - протокол `RoutingProvider`;
  - ошибки `RoutingUnavailable` (503) и `UnreachablePoint` (422, с номером точки).
- `valhalla.py`:
  - матрица блоками 100×100, не больше 4 одновременно;
  - маршрут с отрезками и линией polyline6;
  - коэффициент времени;
  - перекрытия передаются аргументом.
- `fake.py`: расстояние по прямой × 1.3, 40 км/ч.
- Настройки `ROUTING_URL`, `ROUTING_DURATION_FACTOR`.
- CLI `route lat,lon lat,lon …`.

**Acceptance criteria:**
- [x] Матрица 250×130 собирается из блоков в правильном порядке (тест на подменённом Valhalla)
- [x] Нет связи / 5xx → `routing_unavailable`; точка без дороги → `unreachable_point` с индексом
- [x] Тесты `-m valhalla`: известная пара точек Алматы даёт правдоподобные время и км; маршрут из 7 точек < 0,5 с

**Verification:** `uv run pytest tests/routing -q` и `uv run pytest -m valhalla tests/routing -q`; `uv run python -m app.cli route …`

**Dependencies:** Task 1

**Files:** `backend/app/routing/{__init__,provider,valhalla,fake}.py`, `backend/app/core/config.py`, `backend/app/cli.py`, `backend/tests/routing/{test_valhalla,test_valhalla_live}.py`, `backend/pyproject.toml` (маркер)

**Scope:** M

---

### - [x] Task 3: Перекрытия дорог: таблица и подстановка в каждый расчёт

**Description:**
- Миграция `0004_road_closures`: таблица из спецификации, GiST-индекс.
- Сервис:
  - создать: круг строит `ST_Buffer`;
  - снять досрочно;
  - список «действующие / прошлые»;
  - `active_closures(at)`.
- Срок по умолчанию «до утра» — ближайшие 08:00 по Алматы.
- `get_routing()` загружает действующие перекрытия и отдаёт провайдер, который подставляет их в каждый запрос.
- Если по итогам Task 1 матрица перекрытия не учитывает — пересчёт затронутых пар маршрутом.

**Acceptance criteria:**
- [x] Перекрытие действует с `starts_at` до срока или до снятия; в 08:00 перестаёт само (тест с `FakeClock`)
- [x] Каждый запрос к провайдеру получает ровно действующие перекрытия (тест)
- [x] Создание и снятие — в журнале с автором; радиус вне 20–300 м и точка вне зоны → понятные ошибки

**Verification:** pytest `tests/routing/test_closures.py`; `-m valhalla`: перекрытие удлиняет маршрут и матрицу, после снятия — как раньше

**Dependencies:** Task 2

**Files:** `backend/alembic/versions/0004_road_closures.py`, `backend/app/routing/{closures_models,closures_service,deps}.py`, `backend/app/models.py`, `backend/tests/routing/test_closures.py`

**Scope:** M

---

### - [x] Task 4: API: статус, проверка маршрута, перекрытия

**Description:** Эндпоинты:
- `GET /routing/status`: доступен ли сервер, дата карты, число действующих перекрытий;
- `POST /routing/route`: 2–10 точек;
- `GET /road-closures?state=active|past`, `POST /road-closures`, `POST /road-closures/{id}/end`.

Только company_admin.

**Acceptance criteria:**
- [x] Матрица прав: venue_admin и водитель → 403, аноним → 401 на каждом эндпоинте
- [x] `/routing/route` возвращает время, км, отрезки и линию; при выключенном Valhalla → 503 с понятным текстом
- [x] Покрытие `app/routing` ≥ 90%

**Verification:** pytest `tests/routing/test_api.py`; curl на живом сервере

**Dependencies:** Task 3

**Files:** `backend/app/routing/{schemas,router}.py`, `backend/app/main.py`, `backend/tests/routing/test_api.py`

**Scope:** M

---

## Checkpoint B: backend модуля готов
- [x] Все тесты зелёные, покрытие ≥ 90%, ruff и mypy без ошибок
- [x] `-m valhalla` зелёные на живом сервере
- [x] curl: перекрытие на пути А → Б удлиняет маршрут, после снятия — прежний

---

## Phase 3: Веб-панель

### - [x] Task 5: Раздел «Карта дорог»: перекрытия

**Description:**
- Общий компонент `MapView`: несколько маркеров, круги (GeoJSON-слой), линия маршрута, клик по карте.
- Раздел «Карта дорог»:
  - действующие перекрытия красными кругами;
  - «Отметить перекрытие»: клик → радиус → причина → срок (кнопки «До утра» / «На несколько дней» с датой / «Пока не сниму»);
  - список «Действующие / Прошлые» с кнопкой «Снять»;
  - плашка статуса сервера.

**Acceptance criteria:**
- [x] Отмеченное перекрытие сразу видно кругом на карте и в списке; «Снять» убирает его в «Прошлые»
- [x] Срок по умолчанию — «До утра»; выбор даты для «На несколько дней»
- [x] Сервер маршрутов недоступен → понятная плашка, остальная страница работает

**Verification:** `npm test` (форма и список с замоканной картой); скриншоты

**Dependencies:** Checkpoint B

**Files:** `web/src/components/MapView.tsx`, `web/src/features/roadmap/{api.ts,RoadMapPage.tsx,ClosureForm.tsx,RoadMapPage.test.tsx}`, `web/src/App.tsx`, `web/src/strings.ts`

**Scope:** M

---

### - [x] Task 6: «Проверить маршрут»

**Description:**
- На той же странице режим «Проверить маршрут»: точки А, Б, … кликами (до 10), их можно убирать.
- Показываем линию, общее время и км, время и км по отрезкам.
- Перекрытия видны на той же карте, поэтому объезд виден глазами.
- Декодер polyline6 — 20 строк своего кода, с тестом.

**Acceptance criteria:**
- [x] Две точки → линия по дорогам, время и км; три и больше → отрезки по порядку
- [x] Перекрытие на пути → после пересчёта линия обходит круг
- [x] Декодер polyline6 покрыт тестом на эталонной строке

**Verification:** `npm test`; скриншот с перекрытием и объездом

**Dependencies:** Task 5

**Files:** `web/src/features/roadmap/{RouteChecker.tsx,polyline.ts,polyline.test.ts}`, `web/src/strings.ts`

**Scope:** M

---

## Checkpoint C (финал)
- [x] 7 из 8 критериев успеха SPEC-routing проверены
- [x] Критерий 2 — сравнение с 2GIS: MEGA → Dostyk Plaza 12,6 мин против 13 (после исправления ночных скоростей)
- [x] Все проверки backend и web зелёные
- [x] README: как поднять и обновить карту; `plan.md` — отклонения; схема проекта обновлена
- [x] Коммиты по задачам, push в `main`; итоговый отчёт
