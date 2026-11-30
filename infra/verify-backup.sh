#!/bin/bash
# Проверка копии: восстановить во ВРЕМЕННУЮ базу и посчитать строки. Рабочую базу не трогает.
#   ./infra/verify-backup.sh backups/homeway-20261130-030000
set -euo pipefail
BACKUP="$(cd "${1:?укажите папку копии}" && pwd)"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMPDB="verify_$(date +%s)_$$"
db() {
  docker compose -f "$ROOT/infra/docker-compose.yml" --env-file "$ROOT/.env" exec -T \
    -e T="$TMPDB" db sh -ec "$1"
}
trap 'db "dropdb -U \$POSTGRES_USER --if-exists \$T" </dev/null' EXIT
db 'createdb -U $POSTGRES_USER $T' </dev/null
db 'pg_restore -U $POSTGRES_USER -d $T --exit-on-error' < "$BACKUP/db.dump"
db 'psql -U $POSTGRES_USER -d $T -v ON_ERROR_STOP=1 -Atc "
      select '"'"'users '"'"' || count(*) from users union all
      select '"'"'venues '"'"' || count(*) from venues union all
      select '"'"'employees '"'"' || count(*) from employees union all
      select '"'"'plans '"'"' || count(*) from plans"' </dev/null
if [ -f "$BACKUP/uploads.tgz" ]; then
  echo "фото: $(tar -tzf "$BACKUP/uploads.tgz" | grep -vc '/$' || true)"
fi
echo "Копия исправна"
