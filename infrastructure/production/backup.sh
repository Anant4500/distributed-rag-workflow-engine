#!/usr/bin/env bash
# Saves the database and all uploaded files into backups/<time>. The app keeps running.
# For the development app: COMPOSE_FILE=docker-compose.yml ./infrastructure/production/backup.sh
#
# A backup contains private documents and is NOT encrypted. It does not contain .env.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.production.yml}"
folder="${BACKUP_FOLDER:-backups}"
keep="${BACKUPS_KEPT:-7}"

name="$(date -u +%Y-%m-%d_%H-%M-%S)"
partial="$folder/.$name.partial" # gets its real name only when everything is in it
mkdir -p "$partial"
trap 'rm -rf "$partial"' EXIT

# The database first: a file that is added in between is then only one too many.
docker compose exec -T postgres pg_dump -U postgres --format=custom ragengine > "$partial/database.dump"
docker compose run --rm --no-deps -T migrate python -m app.services.files_archive save > "$partial/files.tar"

# Can it be read again?
docker compose exec -T postgres pg_restore --list < "$partial/database.dump" > /dev/null
tar --warning=no-unknown-keyword -tf "$partial/files.tar" > /dev/null
(cd "$partial" && sha256sum database.dump files.tar > SHA256SUMS)
mv "$partial" "$folder/$name"
trap - EXIT
echo "Saved: $folder/$name ($(du -sh "$folder/$name" | cut -f1))"

# Only folders with a name like above, and never the newest ones.
find "$folder" -mindepth 1 -maxdepth 1 -type d -name '20??-??-??_??-??-??' | sort -r | tail -n "+$((keep + 1))" |
  while IFS= read -r old; do
    rm -rf "$old"
    echo "Deleted, because only $keep are kept: $old"
  done
