# Spec: identity — V1

> Модуль из [CAPABILITY-MAP.md](../CAPABILITY-MAP.md). Статус: **ОДОБРЕНО** (2026-11-27).
> Это первый модуль: вместе с ним создаётся каркас всего монорепо (backend, mobile, web, infra).

## Objective

Дать каждому участнику системы безопасный вход и ровно те права, которые нужны его роли,
и завести **журнал событий**, в который все следующие модули будут записывать действия.

### Роли

| Роль (`role`) | Кто | Где работает |
|---|---|---|
| `company_admin` | Сотрудник HomeWay (диспетчер, руководитель) | Веб-панель |
| `venue_admin` | Админ ресторана / ТЦ / заведения | Мобильное приложение |
| `driver` | Водитель HomeWay | Мобильное приложение |

Привязка `venue_admin` → конкретное заведение и данные водителя (адрес, машина) живут в модуле
`directory`, а не здесь. `identity` знает только «кто ты и какая у тебя роль».

### User stories

1. Как **админ компании**, я создаю аккаунт (телефон, имя, роль) и получаю временный пароль,
   который передаю человеку.
2. Как **любой пользователь**, я вхожу по номеру телефона и паролю. При первом входе система
   требует сменить временный пароль.
3. Как **водитель / админ заведения**, я остаюсь в приложении залогиненным неделями и не
   ввожу пароль каждую ночь.
4. Как **админ компании**, я сбрасываю пароль пользователю (новый временный) или **деактивирую**
   аккаунт. Деактивированный пользователь сразу теряет доступ на всех устройствах.
5. Как **админ компании**, я вижу журнал событий: кто, когда и что сделал.
6. Как **разработчик следующих модулей**, я одной функцией записываю событие в журнал и одной
   зависимостью проверяю роль на эндпоинте.

### Матрица прав (V1, только identity)

| Действие | company_admin | venue_admin | driver |
|---|---|---|---|
| Войти / выйти / сменить свой пароль | ✅ | ✅ | ✅ |
| Посмотреть свой профиль | ✅ | ✅ | ✅ |
| Создать пользователя | ✅ | ❌ | ❌ |
| Список пользователей, поиск | ✅ | ❌ | ❌ |
| Сбросить пароль / деактивировать / активировать | ✅ (кроме самого себя) | ❌ | ❌ |
| Смотреть журнал событий | ✅ | ❌ | ❌ |

Первый `company_admin` создаётся командой CLI на сервере (см. Commands).

## Технические решения

- **Телефон** — логин. Хранится в формате E.164 (`+77011234567`). Принимаем `8 701 123 45 67`,
  `+7 (701) 123-45-67` и т.п., нормализуем. Уникален.
- **Пароль:** минимум 8 символов. Хэш — **argon2id**. Временный пароль — 10 случайных символов
  без похожих (`0/O`, `1/l`); у пользователя флаг `must_change_password = true`.
- **Токены:** JWT access (15 минут) + refresh (30 дней, ротируется при каждом обновлении,
  хранится в БД как хэш → можно отозвать).
  - Мобильное приложение: токены в `expo-secure-store`.
  - Веб-панель: refresh в `httpOnly`, `Secure`, `SameSite=Strict` cookie, access — в памяти.
- **Деактивация / сброс пароля** → все refresh-токены пользователя отзываются; access истекает
  максимум через 15 минут, а для критичных эндпоинтов проверяем `is_active` из БД.
- **Защита входа:** не больше 5 неудачных попыток за 15 минут на пару телефон + IP → `429`.
  Ответ на неверный логин и неверный пароль одинаковый («Неверный телефон или пароль»).
- **Пользователей не удаляем**, только деактивируем: на них ссылаются рейсы и журнал.

### Журнал событий (audit log)

Только добавление (append-only): ни один эндпоинт не меняет и не удаляет записи.

```
audit_events
  id            bigserial PK
  occurred_at   timestamptz  (UTC, по умолчанию now())
  actor_user_id uuid NULL    (NULL = система, например автопересчёт плана)
  actor_role    text NULL
  action        text         ("user.created", "user.deactivated", "auth.login_failed", ...)
  entity_type   text NULL    ("user", позже "trip", "order", ...)
  entity_id     text NULL
  payload       jsonb        (детали: что было → что стало)
  ip            inet NULL
```

Индексы: `(occurred_at)`, `(actor_user_id, occurred_at)`, `(entity_type, entity_id)`.

События identity: `auth.login_succeeded`, `auth.login_failed`, `auth.logout`,
`auth.password_changed`, `user.created`, `user.password_reset`, `user.deactivated`,
`user.activated`, `user.updated`.

Пароли, токены и хэши **никогда** не попадают в `payload`.

### Модель пользователя

```
users
  id                    uuid PK
  phone                 text UNIQUE NOT NULL   (E.164)
  full_name             text NOT NULL
  role                  text NOT NULL CHECK (role IN ('company_admin','venue_admin','driver'))
  password_hash         text NOT NULL
  must_change_password  bool NOT NULL DEFAULT true
  is_active             bool NOT NULL DEFAULT true
  created_at, updated_at timestamptz
  last_login_at         timestamptz NULL

refresh_tokens
  id          uuid PK
  user_id     uuid FK → users
  token_hash  text UNIQUE
  expires_at  timestamptz
  revoked_at  timestamptz NULL
  device      text NULL     ("iPhone 13", "Chrome / macOS" — для журнала)
```

### API (префикс `/api/v1`)

| Метод | Путь | Кто | Что делает |
|---|---|---|---|
| POST | `/auth/login` | все | телефон + пароль → токены + `must_change_password` |
| POST | `/auth/refresh` | все | новый access + новый refresh (ротация) |
| POST | `/auth/logout` | все | отзыв текущего refresh |
| POST | `/auth/change-password` | все | старый + новый пароль; снимает `must_change_password` |
| GET | `/me` | все | свой профиль |
| GET | `/users?role=&q=&active=` | company_admin | список с поиском по имени/телефону, пагинация |
| POST | `/users` | company_admin | создать → вернуть временный пароль (один раз) |
| PATCH | `/users/{id}` | company_admin | изменить имя / телефон |
| POST | `/users/{id}/reset-password` | company_admin | новый временный пароль (один раз) |
| POST | `/users/{id}/deactivate` / `activate` | company_admin | блокировка / разблокировка |
| GET | `/audit-events?actor=&action=&entity_type=&entity_id=&from=&to=` | company_admin | журнал, пагинация, новые сверху |

Ошибки — единый формат: `{"error": {"code": "invalid_credentials", "message": "..."}}`.

### Экраны

**Мобильное приложение (venue_admin, driver):**
- Вход (телефон с маской `+7`, пароль, «показать пароль»).
- Смена временного пароля (обязательна, без неё дальше не пускает).
- Каркас навигации по роли: водитель → вкладки-заглушки «План», «Архив», «Профиль»;
  админ заведения → «Сотрудники», «Ночь», «Архив», «Профиль». Наполнение — в следующих модулях.
- Профиль: имя, телефон, роль, «Сменить пароль», «Выйти».

**Веб-панель (company_admin):**
- Вход, смена временного пароля.
- «Пользователи»: таблица с фильтром по роли и поиском, «Создать», «Сбросить пароль»,
  «Деактивировать». Временный пароль показывается в окне один раз с кнопкой «Скопировать».
- «Журнал событий»: таблица с фильтрами (кто, действие, период).

Если пользователь с ролью `company_admin` входит в мобильное приложение (или водитель — в веб),
показываем понятное сообщение «Этот аккаунт работает в веб-панели / в приложении».

## Tech Stack

| Часть | Технологии |
|---|---|
| backend | Python 3.14 (самая новая версия, которую поддерживает OR-Tools; 3.15 — пока нет), FastAPI, SQLAlchemy 2 (async) + asyncpg, Alembic, Pydantic v2, argon2-cffi, PyJWT, менеджер пакетов **uv** |
| БД | PostgreSQL 16 + PostGIS 3 (PostGIS сразу, понадобится в `directory`) |
| mobile | React Native + Expo (последний стабильный SDK), TypeScript, Expo Router, TanStack Query, expo-secure-store |
| web | React + Vite + TypeScript, React Router, TanStack Query |
| infra | Docker Compose (db, backend), позже — routing |

Точные версии фиксируются lock-файлами (`uv.lock`, `package-lock.json`) при создании проекта.

## Commands

```bash
# инфраструктура
docker compose -f infra/docker-compose.yml up -d db

# backend
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --phone +77010000000 --name "Админ HomeWay"
uv run uvicorn app.main:app --reload --port 8000
uv run pytest --cov=app --cov-report=term-missing
uv run ruff check . --fix && uv run ruff format .
uv run mypy app

# web
cd web
npm install
npm run dev
npm test
npm run lint && npm run typecheck

# mobile
cd mobile
npm install
npx expo start
npm test
npm run lint && npm run typecheck
```

## Project Structure

```
homeway/
├── docs/                      → схема, карта, спецификации
├── infra/
│   └── docker-compose.yml     → db (postgis), backend
├── backend/
│   ├── pyproject.toml
│   ├── alembic/               → миграции
│   ├── app/
│   │   ├── main.py            → FastAPI app, подключение роутеров
│   │   ├── cli.py             → create-admin и прочие команды
│   │   ├── core/              → config, db session, security (jwt, argon2), errors
│   │   ├── audit/             → модель audit_events, record_event(), роутер журнала
│   │   └── identity/          → models, schemas, service, router, deps (require_role)
│   └── tests/
│       ├── conftest.py        → тестовая БД, клиент, фабрики пользователей
│       └── identity/
├── web/
│   └── src/
│       ├── api/               → клиент API, обновление токена
│       ├── features/auth/     → вход, смена пароля
│       ├── features/users/    → пользователи
│       └── features/audit/    → журнал
└── mobile/
    ├── app/                   → Expo Router: (auth)/, (driver)/, (venue)/
    └── src/
        ├── api/
        └── features/auth/
```

Каждый следующий серверный модуль — своя папка в `backend/app/<module>/` с той же раскладкой
(`models`, `schemas`, `service`, `router`).

## Code Style

```python
# backend/app/identity/router.py
@router.post("/users/{user_id}/deactivate", response_model=UserOut)
async def deactivate_user(
    user_id: UUID,
    actor: User = Depends(require_role(Role.COMPANY_ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    user = await identity_service.deactivate(db, user_id=user_id, actor=actor)
    return UserOut.model_validate(user)


# backend/app/identity/service.py
async def deactivate(db: AsyncSession, *, user_id: UUID, actor: User) -> User:
    if user_id == actor.id:
        raise DomainError("cannot_deactivate_self", "Нельзя деактивировать самого себя")
    user = await get_user_or_404(db, user_id)
    user.is_active = False
    await revoke_all_refresh_tokens(db, user_id=user.id)
    await record_event(db, actor=actor, action="user.deactivated",
                       entity_type="user", entity_id=str(user.id))
    await db.commit()
    return user
```

Правила:
- Роутер тонкий: валидация + права + вызов сервиса. Логика — в `service.py`.
- Действие и запись в журнал — в **одной транзакции**.
- Python: `snake_case`, типы везде, `ruff` + `mypy --strict` для `app/`.
- TypeScript: `strict: true`, компоненты `PascalCase`, хуки `useXxx`, без `any`.
- Тексты интерфейса — на русском, вынесены в один файл строк (готовность к казахскому).
- Время в БД и API — UTC (ISO 8601); на экране — Asia/Almaty.

## Testing Strategy

| Уровень | Что | Инструмент |
|---|---|---|
| Unit | нормализация телефона, генерация пароля, JWT, права `require_role` | pytest |
| Интеграция (API + настоящая PostgreSQL) | все эндпоинты таблицы API, включая ошибки и права для каждой роли | pytest + httpx AsyncClient, отдельная тестовая БД в Docker |
| Web / Mobile | утилиты (маска телефона, обновление токена), формы входа | Vitest / Jest + Testing Library |
| Ручная проверка | вход на реальном Android и iPhone через Expo Go | чек-лист в задаче |

Покрытие backend `app/identity` и `app/audit` — **не ниже 90%**. Каждый эндпоинт проверяется
для всех трёх ролей и для анонима (матрица прав = тесты).

## Boundaries

- **Always:** тесты перед каждым коммитом; запись в журнал для каждого изменяющего действия;
  миграции только через Alembic; секреты только через `.env` (в репо — `.env.example`).
- **Ask first:** изменение схемы БД сверх описанной здесь; новые зависимости вне Tech Stack;
  изменение сроков жизни токенов или правил паролей.
- **Never:** коммитить `.env` и ключи; логировать пароли, токены, хэши; удалять или редактировать
  записи журнала; удалять пользователей физически; отключать или удалять падающие тесты без согласования.

## Success Criteria

1. `docker compose up` + миграции + `create-admin` → админ входит в веб-панель.
2. Админ создаёт водителя и админа заведения; каждый входит в мобильное приложение на реальном
   телефоне, обязательно меняет временный пароль и видит каркас своей роли.
3. Телефон в любом из форматов `8 701…`, `+7 (701)…`, `7701…` находит одного и того же пользователя.
4. После деактивации пользователь не может обновить токен, а его следующий запрос к критичному
   эндпоинту отклоняется (≤ 15 минут для остальных).
5. 6-я неудачная попытка входа за 15 минут → `429`.
6. Каждое действие из списка событий identity появляется в журнале с автором и временем;
   в журнале нет ни одного пароля или токена.
7. Водитель и админ заведения получают `403` на всех эндпоинтах `company_admin`.
8. Водитель, не открывавший приложение 29 дней, остаётся залогиненным; через 31 день — просит войти.
9. Тесты зелёные, покрытие ≥ 90%, `ruff`, `mypy`, `lint`, `typecheck` без ошибок.

## Out of Scope (Deferred)

- Вход по SMS-коду — нужны платные SMS; V2.
- Самостоятельное восстановление пароля пользователем — пока сбрасывает админ компании.
- Двухфакторная аутентификация для админов компании — V2.
- Казахский язык интерфейса — строки уже вынесены, перевод позже.
- Несколько уровней админов компании (диспетчер vs руководитель) — пока одна роль `company_admin`.
- Привязка админа к заведению, данные водителя и машины — модуль `directory`.

## Решённые вопросы

1. **Админы заведений — гибрид:** у заведения может быть **один или несколько** админов.
   Связь хранится в `directory` отдельной таблицей «админ ↔ заведение» (многие-ко-многим),
   так что при необходимости один админ сможет вести и несколько заведений без переделки базы.
2. **30 дней** без повторного входа — подтверждено.

## Open Questions

- Сколько админов компании работает одновременно ночью — на дизайн не влияет, уточнить для оценки нагрузки.
