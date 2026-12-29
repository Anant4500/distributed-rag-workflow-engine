#!/usr/bin/env bash
# Sends an address to a project: add-site.sh <address> <container>:<port>
#   ./infrastructure/door/add-site.sh evidoc.example.org evidoc-web:80
# The container must have joined the Docker network "door". The certificate comes by itself.
set -euo pipefail
cd "$(dirname "$0")"
# These may be set for a project, but here the door is meant.
unset COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_PROJECT_NAME
export MSYS_NO_PATHCONV=1 # Git Bash on Windows would change the paths inside the container

address="${1:-}"
target="${2:-}"
if [[ ! "$address" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ || ! "$target" =~ ^[a-z0-9][a-z0-9_-]*:[0-9]{2,5}$ ]]; then
  echo "Usage: $0 evidoc.example.org evidoc-web:80" >&2
  exit 1
fi

file="config/sites/$address.caddy"
old=""
[[ -e "$file" ]] && old="$(cat "$file")"
cat > "$file" <<SITE
$address {
	reverse_proxy $target {
		# While a new version starts, people wait a moment instead of seeing an error.
		lb_try_duration 15s
	}
}
SITE

door() { docker compose exec -T door caddy "$@" --config /etc/caddy/Caddyfile; }
if ! problem="$(door validate 2>&1)"; then
  # The other projects must go on, so nothing is left of this one.
  if [[ -n "$old" ]]; then printf '%s\n' "$old" > "$file"; else rm "$file"; fi
  echo "$problem" | tail -n 3 >&2
  echo "Nothing was changed. Does the door run? docker compose -f infrastructure/door/docker-compose.yml up -d" >&2
  exit 1
fi
door reload --address unix//run/admin.sock > /dev/null 2>&1
echo "https://$address now leads to $target."
