#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up -d --wait postgres redis
echo 'PostgreSQL: localhost:55432. Redis: localhost:56379.'
echo 'Optional local model: docker compose --profile local-model up -d ollama'
echo 'Then: bash scripts/run_local.sh'
