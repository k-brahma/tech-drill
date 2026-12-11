#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CORE_DIR="$ROOT_DIR/tech-drill-core"
COMPOSE_ARGS=(-f docker-compose.dev.yml)

cd "$CORE_DIR"

if [[ -f docker-compose.local-ports.yml ]]; then
  COMPOSE_ARGS+=(-f docker-compose.local-ports.yml)
fi

printf -v PLAYWRIGHT_ARGS "%q " "$@"
PLAYWRIGHT_ARGS="${PLAYWRIGHT_ARGS% }"

docker compose "${COMPOSE_ARGS[@]}" up -d frontend
docker compose "${COMPOSE_ARGS[@]}" exec frontend sh -lc "IN_DOCKER=1 npx playwright test ${PLAYWRIGHT_ARGS}"
