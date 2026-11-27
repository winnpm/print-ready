#!/usr/bin/env bash
# Check a running PrintReady: the health endpoint, then the end-to-end tests in a real browser (spec 09).
#   deploy/check.sh https://3-91-12-34.sslip.io
# The assistant test scripts its own replies, so it spends no Claude credit.
set -euo pipefail
url="${1:?Usage: deploy/check.sh <url>}"
url="${url%/}"
cd "$(dirname "$0")/.."

echo "Health:"
for i in $(seq 1 30); do
  if body="$(curl -fsS --max-time 10 "${url}/api/health")"; then break; fi
  [ "$i" = 30 ] && { echo "No answer from ${url}/api/health" >&2; exit 1; }
  sleep 10
done
echo "  ${body}"
case "$body" in *'"slicer":true'*) ;; *) echo "PrusaSlicer is missing on the server." >&2; exit 1 ;; esac

echo "End-to-end tests against ${url}:"
docker run --rm --ipc=host -v "$PWD/frontend:/app" -w /app -e BASE_URL="$url" \
  mcr.microsoft.com/playwright:v1.65.1-noble npx playwright test
