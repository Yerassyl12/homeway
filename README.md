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

База HomeWay слушает порт **5433** (5432 часто занят другими проектами).
