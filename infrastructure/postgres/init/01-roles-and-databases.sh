#!/bin/bash
# Runs ONCE, the first time the Postgres container starts with an empty data volume, as the
# `postgres` superuser. Creates:
#   - app_owner : owns the databases/tables, used only by migrations
#   - app_user  : runtime role for API + worker; NOT superuser, cannot bypass RLS
#   - the main database and a separate *_test database, each with the pgvector extension
# To re-run it, delete the volume: `docker compose down -v` (this ERASES local data).
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_user="$DB_OWNER_USER" -v owner_pw="$DB_OWNER_PASSWORD" \
  -v app_user="$DB_APP_USER" -v app_pw="$DB_APP_PASSWORD" <<'EOSQL'
CREATE ROLE :"owner_user" LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
EOSQL

for db in "$APP_DB_NAME" "${APP_DB_NAME}_test"; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v db="$db" -v owner_user="$DB_OWNER_USER" -v app_user="$DB_APP_USER" <<'EOSQL'
CREATE DATABASE :"db" OWNER :"owner_user";
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"db" TO :"app_user";
\connect :"db"
CREATE EXTENSION IF NOT EXISTS vector;
EOSQL
  echo "initialised database $db"
done
