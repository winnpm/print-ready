#!/usr/bin/env bash
# Copy PrintReady to the server, build, restart, and check it (spec 09).
#   deploy/deploy.sh <server IP or name> [path to the SSH key]
# Keeps job data and certificates (Docker volumes). Needs .env.production, at the top of the repo or in deploy/
# (see deploy/env.production.example).
set -euo pipefail
host="${1:?Usage: deploy/deploy.sh <server IP> [ssh key]}"
key="${2:-}"
cd "$(dirname "$0")/.."

env_file=.env.production
[ -f "$env_file" ] || env_file=deploy/.env.production
if [ ! -f "$env_file" ]; then
  echo "Make .env.production from deploy/env.production.example first." >&2
  exit 1
fi
site="$(grep -E '^SITE_ADDRESS=' "$env_file" | cut -d= -f2- | tr -d '[:space:]')"
if [ -z "$site" ]; then
  echo "Set SITE_ADDRESS in ${env_file}." >&2
  exit 1
fi

ssh_cmd=(ssh -o StrictHostKeyChecking=accept-new)
[ -n "$key" ] && ssh_cmd+=(-i "$key")
remote="ubuntu@${host}"

echo "Waiting for the server's first-boot set-up to finish…"
"${ssh_cmd[@]}" "$remote" 'cloud-init status --wait >/dev/null; docker --version'

echo "Copying the code…"
rsync -az --delete -e "${ssh_cmd[*]}" \
  --exclude .git --exclude .env --exclude .env.production --exclude node_modules --exclude .next \
  --exclude '*.tsbuildinfo' --exclude __pycache__ --exclude .pytest_cache --exclude .hypothesis \
  --exclude backend/data --exclude frontend/e2e/results --exclude frontend/e2e/screens --exclude .DS_Store \
  ./ "${remote}:/opt/printready/"
# The settings, readable by the owner only. Never printed.
# (Through ssh rather than rsync --chmod, which the rsync that ships with macOS lacks.)
"${ssh_cmd[@]}" "$remote" 'umask 077 && cat > /opt/printready/.env' < "$env_file"

echo "Building and restarting (the first build takes several minutes)…"
"${ssh_cmd[@]}" "$remote" 'cd /opt/printready \
  && docker compose -f docker-compose.prod.yml up -d --build --remove-orphans \
  && docker image prune -f >/dev/null'

deploy/check.sh "https://${site}"
