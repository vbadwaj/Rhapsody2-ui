#!/usr/bin/env bash
# Stop systemd SAT-Mutagen stack (sat-mutagen.target).
set -euo pipefail
sudo systemctl stop sat-mutagen.target
echo "Stopped. Status:"
sudo systemctl status sat-mutagen-redis sat-mutagen-celery sat-mutagen-api sat-mutagen-frontend --no-pager 2>/dev/null || true
