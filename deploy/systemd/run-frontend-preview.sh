#!/usr/bin/env bash
# Vite preview for systemd — same conda Node env as start.sh (frontend section).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

if [[ -z "${MINICONDA_ROOT:-}" ]]; then
  if [[ -s "$HOME/miniconda3/etc/profile.d/conda.sh" ]]; then
    MINICONDA_ROOT="$HOME/miniconda3"
  elif [[ -s "/opt/miniforge/etc/profile.d/conda.sh" ]]; then
    MINICONDA_ROOT="/opt/miniforge"
  elif [[ -s "$HOME/anaconda3/etc/profile.d/conda.sh" ]]; then
    MINICONDA_ROOT="$HOME/anaconda3"
  else
    MINICONDA_ROOT="$HOME/miniconda3"
  fi
fi
CONDA_FRONTEND_ENV="${CONDA_FRONTEND_ENV:-${CONDA_FRONTEND_ENV}"

source "$MINICONDA_ROOT/etc/profile.d/conda.sh"
conda activate "$CONDA_FRONTEND_ENV"
hash -r
cd "$REPO"

echo "[run-frontend-preview] building frontend dist..." >&2
npm run build

exec npm run preview --silent -- --strictPort
