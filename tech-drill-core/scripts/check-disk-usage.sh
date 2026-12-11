#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$ROOT_DIR"

docker compose exec -T backend python manage.py check_disk_usage \
  --path "${ZEN_DISK_CHECK_PATH:-/}" \
  --threshold "${ZEN_DISK_WARNING_THRESHOLD:-85}" \
  --critical-threshold "${ZEN_DISK_CRITICAL_THRESHOLD:-95}" \
  --cooldown-minutes "${ZEN_DISK_ALERT_COOLDOWN_MINUTES:-360}"
