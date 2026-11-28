# TODO: identity

Plan: [plan.md](identity-plan.md) · Spec: [SPEC-identity.md](../../docs/specs/SPEC-identity.md)

Общая проверка для любой задачи backend: `cd backend && uv run pytest && uv run ruff check . && uv run mypy app`

---

## Phase 1: Фундамент backend

### - [x] Task 1: Каркас монорепо, Docker с PostGIS, backend с `/health`

**Description:** Структура папок из спецификации, `.gitignore`, `.env.example`, `infra/docker-compose.yml`
с PostgreSQL 16 + PostGIS, backend-проект на uv (FastAPI, SQLAlchemy async, Alembic, pytest, ruff,
mypy), настройки через переменные окружения, единый формат ошибок, эндпоинт `/api/v1/health`,
который проверяет соединение с БД. Тестовая инфраструктура (`conftest.py`) с отдельной тестовой БД.

**Acceptance criteria:**
- [ ] `docker compose up -d db` поднимает PostGIS; `SELECT postgis_version()` работает
- [ ] `GET /api/v1/health` → `{"status":"ok","db":"ok"}`
- [ ] `uv run pytest` запускает тест health на тестовой БД и проходит

**Verification:** pytest зелёный; ruff и mypy без ошибок; ручной `curl localhost:8000/api/v1/health`

**Dependencies:** нет

**Files:** `infra/docker-compose.yml`, `.gitignore`, `.env.example`, `backend/pyproject.toml`,
`backend/app/main.py`, `backend/app/core/{config,db,errors}.py`, `backend/alembic/*`, `backend/tests/conftest.py`

**Scope:** L (каркас — исключение из правила 5 файлов: файлы конфигурации, логики почти нет)

---

### - [x] Task 2: Таблица пользователей, телефон, пароли, команда `create-admin`

**Description:** Модель `users` и миграция. Нормализация телефона в E.164 для форматов `8 701…`,
`+7 (701)…`, `7701…`, `87011234567`. Хэширование argon2id, генератор временного пароля без
похожих символов. CLI `python -m app.cli create-admin --phone --name`, который выводит временный
пароль.

**Acceptance criteria:**
- [ ] Все форматы телефона из спецификации дают один и тот же E.164; мусор → понятная ошибка
- [ ] Повторный телефон отклоняется (уникальность в БД)
- [ ] `create-admin` создаёт `company_admin` с `must_change_password=true` и печатает пароль один раз

**Verification:** unit-тесты нормализации и паролей; ручной запуск CLI

**Dependencies:** Task 1

**Files:** `backend/app/identity/models.py`, `backend/app/identity/phone.py`, `backend/app/core/security.py`,
`backend/app/cli.py`, `backend/alembic/versions/0001_users.py`, `backend/tests/identity/test_phone_and_passwords.py`

**Scope:** M

---

### - [x] Task 3: Журнал событий: таблица, `record_event()`, просмотр журнала

**Description:** Таблица `audit_events` (append-only) с индексами. Функция `record_event()`, которая
пишет в той же транзакции, что и вызывающий код, и вычищает из `payload` запрещённые ключи
(`password`, `token`, `hash` …). Эндпоинт `GET /audit-events` с фильтрами и пагинацией (пока без
проверки роли — роль добавится в Task 4, сразу после появления входа).

**Acceptance criteria:**
- [ ] Событие, записанное внутри откатившейся транзакции, не сохраняется
- [ ] Ключи с паролями и токенами в `payload` не сохраняются (тест)
- [ ] Фильтры `actor`, `action`, `entity_type`, `entity_id`, `from`, `to` работают; время отдаётся в UTC ISO 8601

**Verification:** интеграционные тесты на тестовой БД

**Dependencies:** Task 2

**Files:** `backend/app/audit/{models,service,router}.py`, `backend/alembic/versions/0002_audit.py`, `backend/tests/audit/test_audit.py`

**Scope:** M

---

## Phase 2: Вход

### - [x] Task 4: Вход и `/me`

**Description:** `POST /auth/login` (телефон + пароль → access JWT 15 минут + refresh 30 дней, хэш
refresh в таблице `refresh_tokens`), `GET /me`. Зависимости `current_user` (пользователь грузится
из БД на каждом запросе и должен быть активным) и `require_role(...)`. `/audit-events` закрывается
для всех, кроме `company_admin`. События `auth.login_succeeded` и `auth.login_failed`.

**Acceptance criteria:**
- [ ] Верные данные → токены и `must_change_password`; неверный телефон и неверный пароль → одинаковый ответ `invalid_credentials`
- [ ] `/me` без токена → 401, с истёкшим → 401, у деактивированного → 401
- [ ] Водитель и админ заведения на `/audit-events` получают 403

**Verification:** интеграционные тесты для каждой роли и для анонима

**Dependencies:** Task 3

**Files:** `backend/app/identity/{router,service,deps,schemas}.py`, `backend/alembic/versions/0003_refresh_tokens.py`, `backend/tests/identity/test_login.py`

**Scope:** M

---

### - [x] Task 5: Обновление токена с ротацией и выход

**Description:** `POST /auth/refresh`: старый refresh отзывается, выдаётся новая пара. Токен
принимается из тела (мобильное приложение) или из httpOnly cookie (веб; при входе с веб-клиента
cookie выставляется). Повторное использование уже отозванного refresh → отзыв **всех** токенов
пользователя (защита от кражи). `POST /auth/logout`. Событие `auth.logout`.

**Acceptance criteria:**
- [ ] Refresh работает один раз; второй раз тем же токеном → 401 и все сессии пользователя отозваны
- [ ] Refresh старше 30 дней → 401 (тест со сдвигом времени)
- [ ] После logout этот refresh не работает, а другие устройства пользователя продолжают работать

**Verification:** интеграционные тесты

**Dependencies:** Task 4

**Files:** `backend/app/identity/{router,service,tokens}.py`, `backend/tests/identity/test_refresh_logout.py`

**Scope:** S

---

### - [x] Task 6: Лимит неудачных попыток входа

**Description:** Таблица `login_attempts`; больше 5 неудачных попыток за 15 минут на пару
телефон + IP → `429 too_many_attempts` с подсказкой, через сколько повторить. Успешный вход
сбрасывает счётчик.

**Acceptance criteria:**
- [ ] 6-я неудачная попытка за 15 минут → 429, даже с верным паролем
- [ ] Через 15 минут (сдвиг времени в тесте) вход снова возможен
- [ ] С другого IP тот же телефон не блокируется

**Verification:** интеграционные тесты

**Dependencies:** Task 4

**Files:** `backend/app/identity/{rate_limit,service}.py`, `backend/alembic/versions/0004_login_attempts.py`, `backend/tests/identity/test_rate_limit.py`

**Scope:** S

---

### - [x] Task 7: Смена пароля и обязательная смена временного

**Description:** `POST /auth/change-password` (старый + новый, минимум 8 символов, новый ≠ старый).
Пока `must_change_password=true`, все эндпоинты, кроме `change-password`, `logout`, `refresh` и `/me`,
отвечают `403 password_change_required`. Событие `auth.password_changed`; остальные сессии
пользователя отзываются.

**Acceptance criteria:**
- [ ] С временным паролем доступны только разрешённые эндпоинты
- [ ] После смены флаг снят, старый пароль не работает, другие устройства разлогинены
- [ ] Короткий пароль и новый = старый → понятные ошибки

**Verification:** интеграционные тесты

**Dependencies:** Task 5

**Files:** `backend/app/identity/{router,service,deps}.py`, `backend/tests/identity/test_change_password.py`

**Scope:** S

---

## Checkpoint A: вход работает
- [ ] Все тесты зелёные, ruff и mypy чистые
- [ ] Вручную через curl: `create-admin` → вход → смена пароля → `/me` → refresh → logout
- [ ] Показать пользователю, получить ОК

---

## Phase 3: Управление пользователями (backend)

### - [x] Task 8: Создание, список, поиск и редактирование пользователей

**Description:** `POST /users` (телефон, имя, роль → временный пароль в ответе один раз),
`GET /users` (фильтры `role`, `active`, поиск `q` по имени и телефону, пагинация),
`PATCH /users/{id}` (имя, телефон). Только `company_admin`. События `user.created`, `user.updated`.

**Acceptance criteria:**
- [ ] Созданный пользователь входит с временным паролем и обязан его сменить
- [ ] Поиск по части имени и по номеру в любом формате находит пользователя
- [ ] Остальные роли → 403; дубликат телефона → 409

**Verification:** интеграционные тесты

**Dependencies:** Task 7

**Files:** `backend/app/identity/{users_router,users_service,schemas}.py`, `backend/tests/identity/test_users.py`

**Scope:** M

---

### - [x] Task 9: Сброс пароля, деактивация и активация

**Description:** `POST /users/{id}/reset-password` (новый временный пароль, все сессии отозваны),
`POST /users/{id}/deactivate` и `/activate`. Нельзя применить к самому себе. События
`user.password_reset`, `user.deactivated`, `user.activated`.

**Acceptance criteria:**
- [ ] После деактивации следующий же запрос пользователя → 401, refresh не работает
- [ ] После сброса старый пароль не работает, новый временный требует смены
- [ ] Действие над самим собой → 400 `cannot_modify_self`

**Verification:** интеграционные тесты

**Dependencies:** Task 8

**Files:** `backend/app/identity/{users_router,users_service}.py`, `backend/tests/identity/test_user_admin_actions.py`

**Scope:** S

---

## Checkpoint B: backend модуля готов
- [ ] Матрица прав из спецификации покрыта тестами для всех ролей и анонима
- [ ] Покрытие `app/identity` и `app/audit` ≥ 90%
- [ ] В журнале есть все события identity, в нём нет секретов (тест сканирует payload)
- [ ] Показать пользователю, получить ОК

---

## Phase 4: Веб-панель

### - [x] Task 10: Каркас веб-панели, вход и смена пароля

**Description:** Vite + React + TypeScript (strict), React Router, TanStack Query, прокси `/api` на
backend. API-клиент: access в памяти, при 401 — один `refresh` через cookie и повтор запроса.
Экраны «Вход» (маска `+7`) и «Смена временного пароля». Файл строк на русском. Если входит не
`company_admin` → сообщение «Этот аккаунт работает в мобильном приложении».

**Acceptance criteria:**
- [ ] Админ входит, при временном пароле попадает на смену пароля, потом на главную
- [ ] Перезагрузка страницы не разлогинивает (refresh через cookie)
- [ ] Водитель видит сообщение про мобильное приложение и не получает доступ

**Verification:** `npm test` (маска телефона, повтор запроса после refresh), `npm run typecheck && npm run lint && npm run build`; ручная проверка в браузере

**Dependencies:** Checkpoint B

**Files:** `web/package.json`, `web/vite.config.ts`, `web/src/api/client.ts`, `web/src/features/auth/*`, `web/src/strings.ts`

**Scope:** L (каркас)

---

### - [x] Task 11: Страница «Пользователи»

**Description:** Таблица с фильтром по роли, по активности и поиском; «Создать» (форма: телефон,
имя, роль); окно с временным паролем и кнопкой «Скопировать», которое показывается один раз;
действия «Сбросить пароль», «Деактивировать» / «Активировать» с подтверждением. Для своей строки
действия недоступны.

**Acceptance criteria:**
- [ ] Создание, поиск, сброс и деактивация работают с реальным backend
- [ ] Ошибки backend (дубликат телефона и т.п.) показываются понятным текстом
- [ ] Временный пароль нельзя увидеть повторно после закрытия окна

**Verification:** тесты компонентов (форма, окно пароля); ручная проверка всего сценария

**Dependencies:** Task 10

**Files:** `web/src/features/users/{UsersPage,CreateUserDialog,TempPasswordDialog,api}.tsx`

**Scope:** M

---

### - [x] Task 12: Страница «Журнал событий»

**Description:** Таблица событий (время по Алматы, кто, действие по-русски, объект, детали),
фильтры по пользователю, действию и периоду, подгрузка следующих страниц.

**Acceptance criteria:**
- [ ] Действия из Task 11 сразу видны в журнале с автором
- [ ] Время показано по Алматы (UTC+5), фильтр по периоду работает
- [ ] Коды действий переведены на русский (`user.deactivated` → «Пользователь деактивирован»)

**Verification:** тест форматирования времени и перевода действий; ручная проверка

**Dependencies:** Task 11

**Files:** `web/src/features/audit/{AuditPage,api,actionLabels}.ts(x)`

**Scope:** S

---

## Checkpoint C: веб-панель
- [ ] `npm run build` без ошибок, тесты зелёные
- [ ] Критерии успеха 1, 3, 4, 6, 7 из спецификации проверены в браузере
- [ ] Показать пользователю, получить ОК

---

## Phase 5: Мобильное приложение

### - [x] Task 13: Каркас Expo, вход и смена пароля

**Description:** Expo (последний стабильный SDK) + TypeScript (strict) + Expo Router + TanStack
Query. Адрес API из `.env`. Токены в `expo-secure-store`, автоматический refresh. Экраны «Вход» и
«Смена временного пароля». Если входит `company_admin` → «Этот аккаунт работает в веб-панели».

**Acceptance criteria:**
- [ ] Водитель входит на реальном телефоне через Expo Go и меняет временный пароль
- [ ] Перезапуск приложения не разлогинивает
- [ ] Админ компании видит сообщение про веб-панель

**Verification:** `npm test`, `npm run typecheck && npm run lint`; ручная проверка на Android и iPhone

**Dependencies:** Checkpoint B (от веб-панели не зависит)

**Files:** `mobile/package.json`, `mobile/app/(auth)/{login,change-password}.tsx`, `mobile/src/api/client.ts`, `mobile/src/features/auth/session.ts`, `mobile/src/strings.ts`

**Scope:** L (каркас)

---

### - [x] Task 14: Навигация по ролям, профиль и выход

**Description:** После входа маршрутизация по роли: водитель → вкладки «План», «Архив», «Профиль»;
админ заведения → «Сотрудники», «Ночь», «Архив», «Профиль» (всё, кроме профиля, — заглушки).
Профиль: имя, телефон, роль, «Сменить пароль», «Выйти». При 401 после неудачного refresh —
возврат на экран входа.

**Acceptance criteria:**
- [ ] Каждая роль видит свои вкладки
- [ ] «Выйти» отзывает токен на сервере и очищает хранилище
- [ ] Деактивация админом в веб-панели → приложение возвращает на вход при следующем запросе

**Verification:** тесты навигации по роли; ручная проверка на реальных телефонах

**Dependencies:** Task 13

**Files:** `mobile/app/(driver)/_layout.tsx`, `mobile/app/(venue)/_layout.tsx`, `mobile/app/profile.tsx`, `mobile/src/features/auth/useRoleRedirect.ts`

**Scope:** M

---

## Checkpoint D (финал модуля identity)
- [ ] Все 9 критериев успеха из `SPEC-identity.md` выполнены, 2 и 8 проверены на реальных Android и iPhone
- [ ] Все тесты зелёные во всех трёх проектах, линтеры и проверка типов чистые
- [ ] README с командами запуска
- [ ] Показать пользователю → переходим к спецификации `directory` и `routing`
