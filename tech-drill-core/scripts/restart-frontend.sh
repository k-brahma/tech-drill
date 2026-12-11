#!/usr/bin/env bash
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$REPO_ROOT"

if [ -f "docker-compose.local-ports.yml" ]; then
  docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml restart frontend
else
  docker compose -f docker-compose.dev.yml restart frontend
fi
