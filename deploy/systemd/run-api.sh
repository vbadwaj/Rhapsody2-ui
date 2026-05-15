#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
set -a
[[ -f "$REPO/.env.backend" ]] && source "$REPO/.env.backend"
[[ -f /etc/sat-mutagen/environment ]] && source /etc/sat-mutagen/environment
set +a
: "${PYTHON_VENV:?Set PYTHON_VENV in /etc/sat-mutagen/environment}"
: "${API_HOST:=127.0.0.1}"
: "${API_PORT:?Set API_PORT in .env.backend or /etc/sat-mutagen/environment}"
cd "$REPO/backend"
exec "$PYTHON_VENV/bin/python" -m uvicorn main:app --host "$API_HOST" --port "$API_PORT" ${UVICORN_EXTRA_ARGS:-}
