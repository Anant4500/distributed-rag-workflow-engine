#!/usr/bin/env bash
# Writes .env for the server, with long random passwords. Usage: new-env.sh evidoc.example.org [file]
set -euo pipefail
umask 077 # only the owner may read what this writes
cd "$(dirname "$0")/../.."

address="${1:-}"
file="${2:-.env}"
if [[ ! "$address" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
  echo "Name the address of the website, for example: $0 evidoc.example.org" >&2
  exit 1
fi
if [[ -e "$file" ]]; then
  echo "$file exists already. With new passwords, the app could not open its own data any more." >&2
  exit 1
fi

content="$(cat .env.production.example)"
content="${content/$'\n'SITE_ADDRESS=$'\n'/$'\n'SITE_ADDRESS=$address$'\n'}"
for name in POSTGRES_SUPERUSER_PASSWORD DB_OWNER_PASSWORD DB_APP_PASSWORD REDIS_PASSWORD S3_SECRET_KEY JWT_SECRET; do
  content="${content/$'\n'$name=$'\n'/$'\n'$name=$(openssl rand -hex 32)$'\n'}"
done
printf '%s\n' "$content" > "$file"
echo "Written: $file. Keep a copy of it in a password manager, and never commit it."
