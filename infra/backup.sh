#!/bin/bash
# Резервная копия: база + загруженные фото. Старше KEEP_DAYS дней удаляется.
#   ./infra/backup.sh              → backups/homeway-<дата>/
# На сервере: cron раз в день + копировать папку на ДРУГОЙ диск или компьютер.
set -euo pipefail
umask 077  # внутри адреса и телефоны людей
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="${BACKUP_DIR:-$ROOT/backups}"
UPLOADS="${UPLOADS_DIR:-$ROOT/backend/var/uploads}"
KEEP_DAYS="${KEEP_DAYS:-14}"
NAME="homeway-$(date +%Y%m%d-%H%M%S)"
TMP="$DIR/.$NAME.part"
mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT

docker compose -f "$ROOT/infra/docker-compose.yml" --env-file "$ROOT/.env" exec -T db \
  sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$TMP/db.dump"
if [ -d "$UPLOADS" ]; then
  tar -czf "$TMP/uploads.tgz" -C "$UPLOADS" .
fi
# Готовое имя — только у целой копии: оборванная останется .part и удалится.
mv "$TMP" "$DIR/$NAME"
find "$DIR" -maxdepth 1 -type d -name 'homeway-*' -mtime +"$KEEP_DAYS" -exec rm -rf {} +
echo "$DIR/$NAME"
