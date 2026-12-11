#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
LOCK_FILE="${ZEN_DOCKER_PRUNE_LOCK:-/tmp/zen-docker-prune.lock}"
PRUNE_UNTIL="${ZEN_DOCKER_PRUNE_UNTIL:-168h}"
DRY_RUN=0

usage() {
  cat <<'USAGE'
Usage: safe-docker-prune.sh [--dry-run]

Safely prunes old Docker build cache and unused images only.
It never runs docker system prune and never prunes volumes.

Environment:
  ZEN_DOCKER_PRUNE_UNTIL  Docker prune age filter. Default: 168h
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: .env not found at $ENV_FILE" >&2
  exit 1
fi

ENV_VALUE="$(grep -E '^ENV=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '[:space:]')"
if [[ "$ENV_VALUE" != "PROD" && "$ENV_VALUE" != "prod" ]]; then
  echo "ERROR: safe prune is intended for production only. ENV=$ENV_VALUE" >&2
  exit 1
fi

if [[ ! "$PRUNE_UNTIL" =~ ^[0-9]+h$ ]]; then
  echo "ERROR: ZEN_DOCKER_PRUNE_UNTIL must be an hour value like 168h" >&2
  exit 1
fi

PRUNE_HOURS="${PRUNE_UNTIL%h}"
if (( PRUNE_HOURS < 24 )); then
  echo "ERROR: ZEN_DOCKER_PRUNE_UNTIL must be at least 24h for safety" >&2
  exit 1
fi

cd "$ROOT_DIR"

run_or_print() {
  if (( DRY_RUN )); then
    printf '[dry-run] %q ' "$@"
    printf '\n'
  else
    "$@"
  fi
}

(
  flock -n 9 || {
    echo "Another safe-docker-prune.sh process is already running"
    exit 0
  }

  echo "[$(date -Is)] Starting safe Docker prune"
  echo "ENV=$ENV_VALUE"
  echo "PRUNE_UNTIL=$PRUNE_UNTIL"
  echo "Before:"
  df -h /
  docker system df

  # Do not use docker system prune or any volume prune command here.
  run_or_print docker builder prune -af --filter "until=$PRUNE_UNTIL"
  run_or_print docker image prune -af --filter "until=$PRUNE_UNTIL"

  echo "After:"
  df -h /
  docker system df
  echo "[$(date -Is)] Finished safe Docker prune"
) 9>"$LOCK_FILE"
