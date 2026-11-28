# TODO: directory

Plan: [plan.md](plan.md) · Spec: [SPEC-directory.md](../docs/specs/SPEC-directory.md)

Общая проверка backend: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`
Общая проверка web: `cd web && npm test && npm run lint && npm run typecheck && npm run build`
Общая проверка mobile: `cd mobile && npm test && npx expo lint && npx tsc --noEmit`

---

## Phase 1: Backend

### - [ ] Task 1: Модуль `geo`: точка, зона обслуживания, разбор ссылки 2GIS / координат

**Description:** Схема `PointIn/PointOut {lat, lon}`, проверка зоны обслуживания (прямоугольник
из `.env`). Функция `parse_location(text)` понимает:
- координаты `43.23, 76.88`;
- длинные ссылки 2GIS с `m=lon,lat` или `/geo/lon,lat`;
- короткие `go.2gis.com/…`: один запрос через `httpx` без чтения страницы, только домены 2GIS, таймаут 3 с, раскрытие редиректа.

Эндпоинт `POST /geo/parse` (company_admin, venue_admin), CLI `parse-location`. Перед написанием
разбора — попросить у пользователя 3–5 настоящих ссылок «Поделиться».

**Acceptance criteria:**
- [ ] Все собранные примеры ссылок и координат дают точку; перепутанные lat/lon и точки вне Алматы → `point_outside_service_area`
- [ ] Ссылка без координат или мусор → `location_not_found` с текстом «поставьте точку вручную»
- [ ] Редирект на чужой домен не выполняется; таймаут → понятная ошибка; тесты не ходят в интернет (`MockTransport`)

**Verification:** pytest `tests/geo`; ручной `uv run python -m app.cli parse-location "<ссылка>"` на настоящей ссылке

**Dependencies:** нет

**Files:** `backend/app/geo/{__init__,schemas,service,router}.py`, `backend/app/core/config.py`, `backend/app/cli.py`, `backend/app/main.py`, `backend/tests/geo/test_parse.py`

**Scope:** M

---

### - [ ] Task 2: Миграция и модели справочников, функция доступа

**Description:** `geoalchemy2`; миграция `0003_directory`:
- `venues`, `venue_admins`, `employees`, `driver_profiles`, `driver_preferred_venues`, `vehicles`;
- ограничения из спецификации: kind, seats 4/6, UNIQUE plate, UNIQUE vehicle.driver_id;
- индексы, включая GiST.

Модели в `app/directory/models.py`. `access.py`: `visible_venue_ids(user)`, `get_venue_for`,
`get_employee_for` (чужое → 404).

**Acceptance criteria:**
- [ ] `alembic upgrade head` / `downgrade -1` / `upgrade head` проходит на чистой БД
- [ ] Нарушение ограничений (5 мест, повтор госномера, вторая машина у водителя) отклоняется базой
- [ ] `visible_venue_ids`: company_admin → все, venue_admin → только связанные, остальные → пусто

**Verification:** pytest `tests/directory/test_models.py`, `test_access.py`; mypy

**Dependencies:** Task 1 (схемы точек)

**Files:** `backend/alembic/versions/0003_directory.py`, `backend/app/directory/{models,access}.py`, `backend/app/models.py`, `backend/tests/directory/{test_models,test_access}.py`, `backend/pyproject.toml`

**Scope:** M

---

### - [ ] Task 3: API заведений и их админов

**Description:** Эндпоинты:
- `/venues`: список с поиском и пагинацией, создание, карточка, PATCH, deactivate/activate;
- `PUT /venues/{id}/admins`: только пользователи с ролью `venue_admin`;
- `/me/venues`.

Журнал: `venue.*`, `venue.admins_changed`.

**Acceptance criteria:**
- [ ] Админ компании создаёт заведение с точкой забора и назначает двух админов; оба видят его в `/me/venues` и `/venues`
- [ ] venue_admin не может создать или изменить заведение (`403`), чужое заведение → `404`; водитель → `403` везде
- [ ] Назначить админом водителя → `422 not_a_venue_admin`; каждое изменение — событие в журнале

**Verification:** pytest `tests/directory/test_venues.py` (матрица прав)

**Dependencies:** Task 2

**Files:** `backend/app/directory/{schemas,venues_service,router}.py`, `backend/app/main.py`, `backend/tests/directory/test_venues.py`

**Scope:** M

---

### - [ ] Task 4: API сотрудников с изоляцией по заведениям

**Description:** Эндпоинты:
- `GET/POST /venues/{id}/employees`;
- `GET /employees` (только company_admin);
- `GET/PATCH /employees/{id}`: заведение не меняется;
- deactivate/activate.

Телефон обязателен, нормализуется `normalize_phone()`. Точка: `{lat, lon}` + `location_source` + `source_link`. В журнал координаты пишутся округлёнными до 3 знаков.

**Acceptance criteria:**
- [ ] Админ заведения добавляет, меняет, деактивирует своих сотрудников; поиск по имени и телефону работает
- [ ] **Админ А на любом эндпоинте с сотрудником или заведением Б → `404`** (отдельный параметризованный тест на каждый эндпоинт)
- [ ] В `payload` журнала нет координат точнее 3 знаков; попытка сменить `venue_id` через PATCH игнорируется / отклоняется

**Verification:** pytest `tests/directory/test_employees.py`, `test_isolation.py`

**Dependencies:** Task 3

**Files:** `backend/app/directory/{schemas,employees_service,router}.py`, `backend/tests/directory/{test_employees,test_isolation}.py`

**Scope:** M

---

### - [ ] Task 5: Хранилище файлов и обработка фото

**Description:** `core/storage.py`:
- интерфейс `Storage` (`save`, `open`, `delete`);
- `LocalStorage` в `backend/var/uploads` (в `.gitignore`), ключи — случайные, без пользовательских имён.

`directory/photos.py`:
- проверка типа по содержимому (JPEG/PNG/WebP/HEIC) и размера ≤ 10 МБ;
- уменьшение до 1280 px, сохранение в JPEG, удаление EXIF.

Первым шагом проверить установку `pillow` и `pillow-heif` на Python 3.14.

**Acceptance criteria:**
- [ ] Фото 4000×3000 с GPS в EXIF → JPEG ≤ 1280 px без EXIF (тест читает EXIF результата)
- [ ] Текстовый файл с расширением `.jpg` и файл > 10 МБ → `422 invalid_photo`
- [ ] Путь вида `../../etc` в ключе невозможен (ключи генерирует сервер; тест)

**Verification:** pytest `tests/test_storage.py`, `tests/directory/test_photos.py`

**Dependencies:** нет (можно параллельно с 3–4)

**Files:** `backend/app/core/storage.py`, `backend/app/directory/photos.py`, `backend/tests/test_storage.py`, `backend/tests/directory/test_photos.py`, `.gitignore`

**Scope:** S

---

### - [ ] Task 6: API водителей: профиль, закреплённые заведения, машина, фото

**Description:** Эндпоинты:
- `GET /drivers` с флагом полноты: есть дом и машина;
- `GET/PUT /drivers/{id}/profile`: дом, заметка, закреплённые заведения;
- `PUT /drivers/{id}/vehicle`: госномер нормализуется, места 4/6;
- `PUT /drivers/{id}/vehicle/photo` (multipart);
- `GET /vehicles/{id}/photo`: админ компании или сам водитель;
- `GET /me/driver-profile`.

Журнал: `driver_profile.updated`, `vehicle.updated`, `vehicle.photo_updated`.

**Acceptance criteria:**
- [ ] Админ компании заполняет водителя целиком; `/drivers?complete=false` показывает тех, у кого нет дома или машины
- [ ] `123 abc 02` и `123ABC02` — один госномер; повтор у другого водителя → `409 plate_taken`
- [ ] Водитель видит своё фото и `/me/driver-profile`, чужое фото → `404`; профиль для пользователя не-водителя → `422`

**Verification:** pytest `tests/directory/test_drivers.py`; затем полный прогон с покрытием

**Dependencies:** Task 2, Task 5

**Files:** `backend/app/directory/{schemas,drivers_service,router}.py`, `backend/tests/directory/test_drivers.py`

**Scope:** M

---

## Checkpoint A: backend модуля готов
- [ ] `uv run pytest --cov=app` зелёный, покрытие `app/directory` и `app/geo` ≥ 90%
- [ ] ruff, mypy без ошибок
- [ ] curl: создать заведение → админа → сотрудника → водителя с машиной и фото; всё видно в журнале
- [ ] Матрица прав из спецификации = тесты (каждая клетка)

---

## Phase 2: Веб-панель

### - [ ] Task 7: Компонент карты `MapPicker` и поле «Ссылка 2GIS или координаты»

**Description:**
- `maplibre-gl` + стиль OpenFreeMap (URL в `VITE_MAP_STYLE_URL`).
- `MapPicker`: карта Алматы, маркер, перетаскивание, клик ставит точку.
- `LocationInput`: поле вставки → `/geo/parse` → маркер на карте и сообщение об ошибке.

**Acceptance criteria:**
- [ ] Вставка ссылки или координат ставит маркер и центрирует карту; ошибка разбора показывается под полем
- [ ] Перетаскивание маркера меняет точку и ставит источник `map_pin`
- [ ] Тесты логики (разбор ответа, состояние источника) без отрисовки карты (maplibre замокан)

**Verification:** `npm test`; ручная проверка в браузере

**Dependencies:** Checkpoint A

**Files:** `web/package.json`, `web/src/components/{MapPicker,LocationInput}.tsx`, `web/src/api/geo.ts`, `web/src/components/LocationInput.test.tsx`, `web/.env.example`

**Scope:** M

---

### - [ ] Task 8: Раздел «Заведения»

**Description:** Пункт меню и страница:
- таблица: название, тип, адрес, админы, число сотрудников, статус;
- поиск;
- диалог создания и изменения: поля, `LocationInput` + `MapPicker` для точки забора, мультивыбор админов из пользователей `venue_admin`;
- деактивация и активация.

**Acceptance criteria:**
- [ ] Создание и изменение заведения с точкой на карте; список обновляется без перезагрузки
- [ ] Мультивыбор админов показывает только `venue_admin`; сохранение отправляет полный список
- [ ] Ошибки сервера (`point_outside_service_area` и др.) показываются по-русски у нужного поля

**Verification:** `npm test` (страница с замоканным API); ручная проверка

**Dependencies:** Task 7

**Files:** `web/src/features/venues/{api.ts,VenuesPage.tsx,VenueDialog.tsx,VenuesPage.test.tsx}`, `web/src/App.tsx`, `web/src/strings.ts`

**Scope:** M

---

### - [ ] Task 9: Раздел «Водители»

**Description:**
- Таблица водителей: машина, мест, закреплённые заведения, отметка «не хватает данных», фильтр по ней.
- Карточка водителя:
  - дом (`LocationInput` + карта), заметка;
  - закреплённые заведения;
  - машина: госномер, марка, цвет, 4/6 мест;
  - загрузка и предпросмотр фото.

**Acceptance criteria:**
- [ ] Заполнение водителя целиком из карточки; отметка «не хватает данных» исчезает
- [ ] Фото загружается с прогрессом/ошибкой, после загрузки видно новое
- [ ] `plate_taken` и прочие ошибки показываются у поля

**Verification:** `npm test`; ручная проверка

**Dependencies:** Task 7

**Files:** `web/src/features/drivers/{api.ts,DriversPage.tsx,DriverCard.tsx,DriversPage.test.tsx}`, `web/src/App.tsx`, `web/src/strings.ts`

**Scope:** M

---

### - [ ] Task 10: Раздел «Сотрудники»

**Description:** Все сотрудники:
- фильтр по заведению, поиск, показать неактивных;
- форма карточки: имя, телефон с маской, должность, точка, подсказка; заведение задаётся только при создании;
- деактивация и активация.

**Acceptance criteria:**
- [ ] Создание, изменение и деактивация сотрудника; телефон в любом формате сохраняется как E.164
- [ ] Фильтр по заведению и поиск по имени и телефону работают
- [ ] Новые строки интерфейса — в `strings.ts`

**Verification:** `npm test`; ручная проверка

**Dependencies:** Task 7

**Files:** `web/src/features/employees/{api.ts,EmployeesPage.tsx,EmployeeDialog.tsx,EmployeesPage.test.tsx}`, `web/src/App.tsx`, `web/src/strings.ts`

**Scope:** M

---

## Checkpoint B: веб-панель
- [ ] Все проверки web зелёные, `npm run build` проходит
- [ ] В браузере: заведение с двумя админами → водитель с машиной и фото → сотрудник по настоящей ссылке 2GIS
- [ ] Показать вам на этом этапе (скриншоты или открыть в браузере)

---

## Phase 3: Мобильное приложение

### - [ ] Task 11: Карта в приложении и список сотрудников с переключателем заведения

**Description:**
- `npx expo install react-native-maps`; компонент `MapPicker` (маркер перетаскивается).
- Вкладка «Сотрудники» вместо заглушки:
  - список с поиском;
  - переключатель заведения, если их несколько (`/me/venues`), выбор запоминается;
  - пустое состояние;
  - кнопка «Добавить».
- Сверить API `react-native-maps` с документацией Expo v58.

**Acceptance criteria:**
- [ ] Админ с одним заведением сразу видит список; с двумя — переключатель
- [ ] Поиск по имени и телефону, обновление списка жестом вниз
- [ ] Карта открывается в Expo Go на Android-эмуляторе

**Verification:** `npm test` (логика переключателя и поиска), lint, typecheck; эмулятор Android

**Dependencies:** Checkpoint A

**Files:** `mobile/package.json`, `mobile/src/components/MapPicker.tsx`, `mobile/src/features/employees/{api.ts,useVenue.ts}`, `mobile/src/app/venue/staff/{_layout,index}.tsx`, `mobile/src/strings.ts`

**Scope:** M

---

### - [ ] Task 12: Карточка сотрудника: добавить, изменить, убрать

**Description:**
- Экраны `staff/new` и `staff/[id]`: имя, телефон с маской (уже есть в приложении), должность.
- Поле «Ссылка 2GIS или координаты» → `/geo/parse` → карта с маркером, маркер двигается пальцем.
- Подсказка водителю.
- «Убрать из списка» с подтверждением.

**Acceptance criteria:**
- [ ] Добавление сотрудника по ссылке 2GIS в эмуляторе → сотрудник сразу виден в веб-панели
- [ ] Ошибки разбора и сервера показываются у полей; без точки сохранить нельзя
- [ ] «Убрать из списка» спрашивает подтверждение и скрывает сотрудника

**Verification:** `npm test` (валидация формы), lint, typecheck; эмулятор Android

**Dependencies:** Task 11

**Files:** `mobile/src/app/venue/staff/{new,[id]}.tsx`, `mobile/src/features/employees/{EmployeeForm.tsx,validation.ts}`, `mobile/src/__tests__/employeeForm.test.ts`, `mobile/src/strings.ts`

**Scope:** M

---

### - [ ] Task 13: Профиль водителя: моя машина и мой дом

**Description:**
- В профиле водителя блок «Моя машина»: фото с токеном доступа в заголовке, марка, цвет, госномер с пробелами, мест.
- Блок «Мой дом»: маленькая карта без перетаскивания.
- Если данных нет: «Обратитесь к администратору».

**Acceptance criteria:**
- [ ] Водитель с машиной и фото видит всё в эмуляторе; без машины — понятное сообщение
- [ ] Фото загружается с авторизацией (без токена в URL)
- [ ] Профиль админа заведения не изменился

**Verification:** lint, typecheck, тест форматирования госномера; эмулятор Android

**Dependencies:** Task 11 (карта)

**Files:** `mobile/src/components/ProfileScreen.tsx`, `mobile/src/features/driver/{api.ts,VehicleCard.tsx}`, `mobile/src/lib/plate.ts`, `mobile/src/__tests__/plate.test.ts`

**Scope:** M

---

## Checkpoint C (финал)
- [ ] Все 9 критериев успеха из SPEC-directory проверены (веб-панель + эмулятор Android; iPhone-симулятор — когда будет Xcode)
- [ ] Все тесты, lint, typecheck, mypy зелёные; покрытие backend ≥ 90%
- [ ] `docs/project-schema.md` и спецификация обновлены, если что-то поменялось; раздел «Отклонения от плана» в `plan.md`
- [ ] Коммиты по задачам, push в `main`; итоговый отчёт
