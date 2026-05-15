#!/usr/bin/env bash
# start-stack-systemd.sh — start Redis + Celery + FastAPI + Vite preview via systemd (no tmux).
#
# One-time install (copies units into /etc/systemd/system):
#   bash deploy/systemd/install.sh
#
# Then run:
#   ./start-stack-systemd.sh
#
# Optional: also enable on boot:
#   ./start-stack-systemd.sh --enable
#
# Stop:
#   sudo systemctl stop sat-mutagen.target
#
# Units use:
#   • Python venv: ~/venvs/sat-mutagen-backend (override in unit drop-in or reinstall from repo)
#   • Frontend:    deploy/systemd/run-frontend-preview.sh → conda ~/.conda/envs/nodejs22
#
# See RUNBOOK.md

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENABLE=false
for arg in "$@"; do
  [[ "$arg" == "--enable" ]] && ENABLE=true
done

need_sudo() { sudo -n true 2>/dev/null || { echo "This script needs sudo for systemctl." >&2; sudo true; }; }

if [[ ! -f /etc/systemd/system/sat-mutagen.target ]]; then
  echo "systemd units not installed yet. Run once:"
  echo "  bash $ROOT/deploy/systemd/install.sh"
  exit 1
fi

need_sudo

sudo systemctl daemon-reload

if $ENABLE; then
  echo "=== Enabling sat-mutagen.target (start on boot) ==="
  sudo systemctl enable sat-mutagen.target
fi

echo "=== Starting sat-mutagen.target (Redis, Celery, API, frontend) ==="
sudo systemctl start sat-mutagen.target

sleep 1
sudo systemctl --no-pager --full status sat-mutagen-redis sat-mutagen-celery sat-mutagen-api sat-mutagen-frontend || true

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo ""
echo "URLs (replace IP if needed):"
echo "  Frontend (Vite):  http://${IP}/"
echo "  API direct:       http://${IP}/api/health"
echo "  Redis should be:  redis-cli -h 127.0.0.1 ping  →  PONG"
echo ""
echo "Logs:  journalctl -u sat-mutagen-api -u sat-mutagen-celery -u sat-mutagen-frontend -f"
echo "Stop:  sudo systemctl stop sat-mutagen.target"
