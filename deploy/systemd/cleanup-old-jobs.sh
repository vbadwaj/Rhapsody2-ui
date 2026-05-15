#!/usr/bin/env bash
# Delete SAT-Mutagen job directories older than 72 hours.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEFAULT_DATA_ROOT="${DATA_ROOT:-@DATA_ROOT@}"

# Load env files if present (DATA_ROOT can be overridden there).
set -a
[[ -f "$REPO_ROOT/.env" ]] && source "$REPO_ROOT/.env"
[[ -f "$REPO_ROOT/.env.backend" ]] && source "$REPO_ROOT/.env.backend"
set +a

DATA_ROOT="${DATA_ROOT:-$DEFAULT_DATA_ROOT}"
JOBS_DIR="$DATA_ROOT/jobs"

if [[ -z "$DATA_ROOT" || "$DATA_ROOT" == "/" ]]; then
  echo "[cleanup-old-jobs] Refusing to run with unsafe DATA_ROOT='$DATA_ROOT'" >&2
  exit 1
fi

if [[ ! -d "$JOBS_DIR" ]]; then
  echo "[cleanup-old-jobs] Jobs directory not found: $JOBS_DIR (nothing to delete)"
  exit 0
fi

echo "[cleanup-old-jobs] Removing job folders older than 72h from: $JOBS_DIR"
find "$JOBS_DIR" -mindepth 1 -maxdepth 1 -type d -mmin +4320 -print -exec rm -rf -- {} +
echo "[cleanup-old-jobs] Done"
