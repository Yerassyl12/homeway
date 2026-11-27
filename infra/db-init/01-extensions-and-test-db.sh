#!/bin/bash
# Выполняется один раз при первом создании тома БД.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
  CREATE EXTENSION IF NOT EXISTS postgis;
  CREATE DATABASE ${POSTGRES_DB}_test OWNER $POSTGRES_USER;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "${POSTGRES_DB}_test" <<-SQL
  CREATE EXTENSION IF NOT EXISTS postgis;
SQL
