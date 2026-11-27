# homeway

Мобильное приложение для HomeWay (Алматы): развозка персонала ресторанов, ТЦ и других
заведений после смены — заявки заведений, умное распределение рейсов по водителям,
отслеживание водителя и архив поездок.

## Документация

- [Схема проекта](docs/project-schema.md) — как всё работает
- [Карта модулей](docs/CAPABILITY-MAP.md) — из чего состоит система и порядок сборки
- [Спецификации модулей](docs/specs/)
- [Текущий план](tasks/plan.md) и [задачи](tasks/todo.md)

## Запуск для разработки

Нужно: Docker, [uv](https://docs.astral.sh/uv/), Node.js.

```bash
cp .env.example .env                                   # один раз
docker compose -f infra/docker-compose.yml --env-file .env up -d db

cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --phone "+7 701 000 00 00" --name "Админ HomeWay"  # первый админ
uv run uvicorn app.main:app --reload --port 8000       # http://localhost:8000/api/v1/health
uv run pytest --cov=app                                # тесты (нужна запущенная db)
uv run ruff check . && uv run mypy                     # линтер и типы
```

### Веб-панель (админ компании)

```bash
cd web
npm install
npm run dev            # http://localhost:5173 (запросы /api проксируются на backend :8000)
npm test               # тесты
npm run typecheck && npm run lint && npm run build
```

### Мобильное приложение (водитель и админ заведения)

Телефон должен достучаться до backend на компьютере:

1. Запустите backend так, чтобы он слушал сеть, а не только localhost:
   `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`
2. Узнайте IP компьютера в Wi-Fi: `ipconfig getifaddr en0` (например `192.168.1.5`).
3. Создайте `mobile/.env` (не коммитится):
   `EXPO_PUBLIC_API_URL=http://192.168.1.5:8000`
4. Телефон и компьютер — в одной Wi-Fi сети. Установите на телефон **Expo Go**.

```bash
cd mobile
npm install
npx expo start         # отсканируйте QR-код камерой (iPhone) или в Expo Go (Android)
npm test               # тесты
npx tsc --noEmit && npx expo lint
```

База HomeWay слушает порт **5433** (5432 часто занят другими проектами).
