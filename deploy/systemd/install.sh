#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DIR/../.." && pwd)"
PYTHON_VENV="${SAT_MUTAGEN_VENV:-$HOME/venvs/sat-mutagen-backend}"
DATA_ROOT="${DATA_ROOT:-$REPO_ROOT/data}"

if [[ ! -x "$PYTHON_VENV/bin/python" ]]; then
  echo "Python venv not found: $PYTHON_VENV" >&2
  exit 1
fi

sudo mkdir -p /etc/sat-mutagen
if [[ ! -f /etc/sat-mutagen/environment ]]; then
  sudo cp "$DIR/sat-mutagen.env.example" /etc/sat-mutagen/environment
  sudo sed -i "s|@REPO_ROOT@|$REPO_ROOT|g" /etc/sat-mutagen/environment
  sudo sed -i "s|@PYTHON_VENV@|$PYTHON_VENV|g" /etc/sat-mutagen/environment
  sudo sed -i "s|@DATA_ROOT@|$DATA_ROOT|g" /etc/sat-mutagen/environment
  echo "Edit /etc/sat-mutagen/environment (API_PORT, REDIS_PORT, etc.) then re-run install."
fi

subst() {
  sed -e "s|@REPO_ROOT@|$REPO_ROOT|g" \
      -e "s|@PYTHON_VENV@|$PYTHON_VENV|g" \
      -e "s|@DATA_ROOT@|$DATA_ROOT|g"
}

for f in "$DIR"/sat-mutagen-*.service "$DIR"/sat-mutagen.target "$DIR"/sat-mutagen-cleanup.timer; do
  [[ -f "$f" ]] || continue
  subst < "$f" | sudo tee "/etc/systemd/system/$(basename "$f")" > /dev/null
done

chmod +x "$DIR/run-api.sh" "$DIR/run-frontend-preview.sh" "$DIR/cleanup-old-jobs.sh"
sudo systemctl daemon-reload
echo "Installed. Set ports in /etc/sat-mutagen/environment, then:"
echo "  sudo systemctl enable --now sat-mutagen.target"
