#!/bin/sh
# Выпустить обновление приложения по воздуху: новые экраны придут на телефоны без переустановки APK.
# Использование: EXPO_PUBLIC_API_URL=http://<адрес сервера>:8000 ./scripts/publish-update.sh
# Адрес должен быть тем же, с которым собран APK. Нативные изменения (разрешения, модули) — только новым APK.
set -e
cd "$(dirname "$0")/.."
: "${EXPO_PUBLIC_API_URL:?укажите EXPO_PUBLIC_API_URL — тот же адрес, что в APK}"
RUNTIME=$(node -p "require('./app.json').expo.version")
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="../local/updates/$RUNTIME/$STAMP"
rm -rf dist
npx expo export -p android --output-dir dist >/dev/null
npx expo config --type public --json > dist/expoConfig.json
mkdir -p "$(dirname "$OUT")"
mv dist "$OUT"
echo "Выпущено: версия $RUNTIME, выпуск $STAMP"
