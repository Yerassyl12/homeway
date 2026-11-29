# TODO: night-orders

Plan: [plan.md](night-orders-plan.md) · Spec: [SPEC-night-orders.md](../../docs/specs/SPEC-night-orders.md)

Проверки: backend `uv run pytest && uv run ruff check . && uv run mypy app`;
web `npm test && npm run lint && npm run typecheck && npm run build`;
mobile `npm test && npx expo lint && npx tsc --noEmit`.

---

## Phase 1: Backend

### - [x] Task 1: Таблицы смены и правила сроков

**Description:**
- Миграция `0005_shifts`: `night_requests`, `night_request_items` (частичный UNIQUE на активные), `driver_shift_absences`.
- `app/shifts/rules.py`:
  - дата смены «сегодня» по Алматы;
  - `exit_at(shift_date, "01:00")`: время до 12:00 → следующий день;
  - окно 18:00–08:00;
  - сроки 18:00 / 21:00 из настроек;
  - `answer_state(now)` → вовремя / поздно / закрыто;
  - `can_add(now, role)`.

**Acceptance:**
- [x] `00:30` смены 28-го = 29-е 00:30 Алматы; `17:00` и `09:00` → ошибка `exit_time_outside_shift`
- [x] Границы 17:59 / 18:00 / 20:59 / 21:00 — тесты; админ компании — без сроков
- [x] upgrade / downgrade / check миграции

**Files:** `backend/alembic/versions/0005_shifts.py`, `backend/app/shifts/{models,rules}.py`, `backend/app/core/config.py`, `backend/app/models.py`, `backend/tests/shifts/test_rules.py`

---

### - [x] Task 2: Просмотр смены и ответ «нужна ли»

**Description:**
- `GET /venues/{id}/shifts/{date|today}`: заявка, люди, сроки, флаги «можно ответить / можно добавить», быстрые кнопки времени.
- `PUT …/answer`:
  - `{needed, expected_people}`;
  - после 18:00 — `answered_late`;
  - после 21:00 — только админ компании.

**Acceptance:**
- [x] Ответ до 18:00 — вовремя, 18:30 — поздно, 21:30 у админа заведения → `409 deadline_passed`
- [x] Чужое заведение → 404; водитель → 403; журнал `shift.answered`
- [x] `expected_people` 1–200, при `needed=false` обнуляется

**Files:** `backend/app/shifts/{schemas,service,router}.py`, `backend/app/main.py`, `backend/tests/shifts/test_answer.py`

---

### - [x] Task 3: Люди в заявке

**Description:**
- `POST …/items`: `{employee_id, exit_time, override?}`.
- `PATCH /shift-items/{id}`: время, разовый адрес.
- `POST /shift-items/{id}/cancel`.
- Правила:
  - добавлять админ заведения может до 21:00, админ компании — всегда (`added_late`);
  - менять и снимать — всегда;
  - только активные сотрудники своего заведения, без повторов.
- Разовый адрес — та же схема `Location`, что и в `directory`.
- Журнал `shift.item_added|updated|cancelled`, координаты округлены.

**Acceptance:**
- [x] После 21:00 админ заведения: добавить → 409, поменять время / снять → можно
- [x] Повтор человека → 409; чужой сотрудник → 404; убранный сотрудник → 422
- [x] Разовый адрес не меняет карточку сотрудника

**Files:** `backend/app/shifts/{schemas,service,router}.py`, `backend/tests/shifts/{test_items,test_isolation}.py`

---

### - [x] Task 4: Для админа компании и для dispatch

**Description:**
- `GET /shifts/{date}`: по каждому активному заведению — ответ (вовремя / поздно / нет), примерно человек, отмечено, поздних изменений.
- `GET /shifts/{date}/late?since=`: поздние ответы для уведомления.
- `GET/PUT/DELETE /shifts/{date}/absences[/{driver_id}]`.
- `GET /shifts/{date}/input`:
  - люди: итоговая точка, время, заведение и точка забора;
  - водители без отметки «не работает», у которых заполнены дом и машина.

**Acceptance:**
- [x] Сводка показывает «не ответили» для заведений без ответа
- [x] Водитель с отметкой не попадает в `/input`; снятые люди не попадают
- [x] Только админ компании (403 остальным)

**Files:** `backend/app/shifts/{service,router,schemas}.py`, `backend/tests/shifts/test_company.py`

---

## Checkpoint A
- [x] Все тесты, покрытие `app/shifts` ≥ 90%, ruff, mypy; curl-сценарий «18:00 / 21:00» с подменой времени

---

## Phase 2: Приложение

### - [x] Task 5: Вкладка «Смена» — ответ «нужна ли»

**Description:**
- Вкладка «Ночь» → «Смена».
- Шапка: дата, переключатель заведения, сроки с обратным отсчётом.
- Блок «Нужна ли сегодня развозка?»: «Да» + число людей → «≈ N машин»; «Нет».
- После 18:00 — пометка «поздний ответ».

**Acceptance:**
- [x] 9 человек → «≈ 3 машины»; ответ сохраняется и виден после перезапуска
- [x] После 21:00 блок только для чтения с подсказкой «Позвоните администратору HomeWay»

**Files:** `mobile/src/app/venue/{_layout,shift}.tsx`, `mobile/src/features/shift/{api.ts,AnswerCard.tsx,cars.ts}`, `mobile/src/__tests__/shift.test.ts`, `mobile/src/strings.ts`

---

### - [x] Task 6: Список, окно времени, разовый адрес

**Description:**
- Сотрудники с галочками и временем справа, поиск.
- Галочка → окно времени: быстрые кнопки, «другое время», «Другой адрес на сегодня» (`LocationField`).
- Последнее выбранное время предлагается по умолчанию.
- После 21:00: только отмеченные, без добавления.

**Acceptance:**
- [x] Отметить 9 человек с двумя разными временами — быстро (проверка в эмуляторе)
- [x] Снять галочку / поменять время после 21:00 работает, добавить — нет
- [x] Разовый адрес виден значком у человека

**Files:** `mobile/src/features/shift/{StaffList.tsx,TimeSheet.tsx,lastTime.ts}`, `mobile/src/app/venue/shift.tsx`, тесты

---

## Checkpoint B
- [x] Эмулятор Android: весь сценарий админа заведения; lint, typecheck, тесты

---

## Phase 3: Веб-панель

### - [x] Task 7: Раздел «Смена» — сводка и поздние ответы

**Description:**
- Дата (по умолчанию сегодня).
- Таблица заведений:
  - статус ответа: вовремя / поздно / **не ответили** (красным);
  - примерно человек, отмечено, поздние изменения.
- Счётчик «поздние ответы» в меню (опрос раз в 30 с) и всплывающее сообщение.

**Files:** `web/src/features/shift/{api.ts,ShiftPage.tsx,LateAnswersNotifier.tsx,ShiftPage.test.tsx}`, `web/src/App.tsx`, `web/src/strings.ts`

---

### - [x] Task 8: Заявка заведения и водители

**Description:**
- Карточка заведения на смену:
  - ответить за заведение;
  - добавить, снять, поменять время и адрес без сроков (поздние помечены).
- Вкладка «Водители»: переключатель «не работает» + причина.

**Files:** `web/src/features/shift/{VenueShiftDialog.tsx,DriversAbsence.tsx}`, тесты

---

## Checkpoint C (финал)
- [x] 8 критериев успеха SPEC-night-orders; все проверки зелёные
- [x] README / схема проекта / plan.md (отклонения); коммиты по задачам, push; отчёт
