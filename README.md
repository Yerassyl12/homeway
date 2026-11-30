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
uv run python -m app.cli parse-location "https://go.2gis.com/6Vpix"   # проверить разбор ссылки 2GIS
uv run pytest --cov=app                                # тесты (нужна запущенная db)
uv run ruff check . && uv run mypy                     # линтер и типы
```

### Резервные копии

```bash
./infra/backup.sh                                      # база и фото → backups/
./infra/verify-backup.sh backups/homeway-<дата>        # восстановить во временную базу и проверить
```

### Сервер маршрутов (Valhalla)

```bash
./infra/routing/update-map.sh      # первый раз и раз в неделю: карта Алматы → тайлы (~10–30 мин)
docker compose -f infra/docker-compose.yml --env-file .env up -d routing
cd backend && uv run pytest -m valhalla       # проверки на живом сервере маршрутов
uv run python -m app.cli parse-location "43.26, 76.92"
```

Подробности — [infra/routing/README.md](infra/routing/README.md).

### Веб-панель (админ компании)

```bash
cd web
npm install
npm run dev            # http://localhost:5173 (запросы /api проксируются на backend :8000)
npm test               # тесты
npm run typecheck && npm run lint && npm run build
```

Карта — MapLibre с бесплатными тайлами OpenFreeMap (без ключа). Другой стиль карты можно указать
в `web/.env`: `VITE_MAP_STYLE_URL=...` (см. `web/.env.example`).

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

#### Android-эмулятор на Mac

Эмулятор «HomeWay_Pixel» (Android 16 с Google Play) уже создан, SDK в `~/Library/Android/sdk`.

```bash
~/Library/Android/sdk/emulator/emulator -avd HomeWay_Pixel &   # запустить телефон
# mobile/.env: EXPO_PUBLIC_API_URL=http://10.0.2.2:8000  (10.0.2.2 — это ваш Mac из эмулятора)
cd mobile && npx expo start --android --localhost             # ставит Expo Go и открывает приложение
```

Если эмулятор восстановился из снимка со старой версией приложения — закройте Expo Go и снова
выполните `npx expo start --android`. При первом открытии карты Android докачивает модуль
Google Maps (минута-две), карта до этого серая.

Карта в приложении — `react-native-maps` (встроен в Expo Go). Для своей сборки под Android
понадобится бесплатный ключ Google Maps SDK — это шаг публикации, не разработки.

Загруженные фото машин лежат в `backend/var/uploads` (не коммитится).

База HomeWay слушает порт **5433** (5432 часто занят другими проектами).
