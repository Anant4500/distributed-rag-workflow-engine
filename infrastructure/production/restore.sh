#!/usr/bin/env bash
# Puts a backup back. EVERYTHING that is in the app now is replaced.
#   ./infrastructure/production/restore.sh backups/2026-12-27_03-00-00
set -euo pipefail
cd "$(dirname "$0")/../.."
export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.production.yml}"
backup="${1:-}"

if [[ ! -f "$backup/SHA256SUMS" ]]; then
  echo "Name the folder of a backup, for example: $0 backups/2026-12-27_03-00-00" >&2
  exit 1
fi
(cd "$backup" && sha256sum --check --quiet SHA256SUMS) || { echo "This backup is damaged. Nothing was changed." >&2; exit 1; }

if [[ "${2:-}" != "--yes" ]]; then
  echo "This replaces all accounts, documents and chats of $(basename "$COMPOSE_FILE") with those of $backup."
  read -r -p 'Type "replace" to go on: ' answer
  [[ "$answer" == "replace" ]] || { echo "Nothing was changed."; exit 1; }
fi

echo "Stopping the app ..."
docker compose stop web api worker workflow-worker email-worker
docker compose up -d --wait postgres redis
docker compose up -d minio

echo "Database ..."
# All in one: the old database is dropped, and created again with its owner and rights.
docker compose exec -T postgres pg_restore -U postgres -d postgres --clean --if-exists --create --exit-on-error < "$backup/database.dump"
echo "Files ..."
docker compose run --rm --no-deps -T migrate python -m app.services.files_archive load < "$backup/files.tar"
# Saved answers and waiting work belong to the old data. The app finds unfinished work in the database.
docker compose exec -T redis redis-cli flushall > /dev/null

echo "Starting the app ..."
docker compose up -d --wait
echo "Done."
