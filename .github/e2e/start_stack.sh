#!/usr/bin/env bash
# Start the whole system for the UI test, with no Open-Meteo and no AWS (P3):
#   a fake Open-Meteo, registry-service on a throwaway SQLite database with North block in season,
#   weather-service, planner-service, and the frontend (production build).
#
# Usage, from the repository root:
#   bash .github/e2e/start_stack.sh
# Locally it keeps running; Ctrl+C stops everything. In CI (CI is set) it returns once all are up
# and leaves them running for the next step. Logs: $STACK_DIR/*.log (a new temp folder by default).

set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
STACK_DIR=${STACK_DIR:-$(mktemp -d)}
mkdir -p "$STACK_DIR"
FAKE_PORT=${FAKE_PORT:-8099}
REGISTRY_PORT=${REGISTRY_PORT:-8000}
WEATHER_PORT=${WEATHER_PORT:-8001}
PLANNER_PORT=${PLANNER_PORT:-8002}
FRONTEND_PORT=${FRONTEND_PORT:-3000}
NORTH_BLOCK_ID=c8f3d1b0-4d2e-5a1b-8b22-1d6e3f702002
PIDS=()

stop_all() {
  if [ ${#PIDS[@]} -gt 0 ]; then
    kill "${PIDS[@]}" 2>/dev/null || true
  fi
}

# Wait until a URL answers, or print the service's log and stop.
wait_for() {
  local name=$1 url=$2
  for _ in $(seq 1 120); do
    if curl -sf -o /dev/null "$url"; then
      echo "$name is up: $url"
      return 0
    fi
    sleep 0.5
  done
  echo "$name did not answer at $url. Last lines of $STACK_DIR/$name.log:" >&2
  tail -n 30 "$STACK_DIR/$name.log" >&2
  stop_all
  exit 1
}

# Run a command in the background with its output in $STACK_DIR/<name>.log.
start() {
  local name=$1
  shift
  "$@" > "$STACK_DIR/$name.log" 2>&1 &
  PIDS+=($!)
}

for port in "$FAKE_PORT" "$REGISTRY_PORT" "$WEATHER_PORT" "$PLANNER_PORT" "$FRONTEND_PORT"; do
  if (echo > "/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "Port $port is already in use. Stop what runs there first." >&2
    exit 1
  fi
done
node_major=$(node --version | sed 's/^v\([0-9]*\).*/\1/')
if [ "$node_major" -lt 24 ]; then
  echo "Node 24 is needed, found $(node --version). Run: nvm use" >&2
  exit 1
fi

if [ -z "${CI:-}" ]; then
  trap stop_all EXIT
fi
echo "Logs: $STACK_DIR"

start fake-open-meteo python3 "$ROOT/.github/e2e/fake_open_meteo.py" "$FAKE_PORT"
wait_for fake-open-meteo "http://127.0.0.1:$FAKE_PORT/v1/forecast"

# A fresh seed database, so a developer's registry.db and PostgreSQL are never touched.
(cd "$ROOT/services/registry-service" && bash seed_registry.sh "$STACK_DIR/registry.db" > /dev/null)
cd "$ROOT/services/registry-service"
DATABASE_URL="sqlite:///$STACK_DIR/registry.db" start registry \
  uv run --locked uvicorn main:app --host 127.0.0.1 --port "$REGISTRY_PORT"
wait_for registry "http://127.0.0.1:$REGISTRY_PORT/health"

# Every seed plot is out of season today: move North block's planting date to 60 days ago.
planted=$(python3 -c 'import datetime; print(datetime.date.today() - datetime.timedelta(days=60))')
curl -sf -o /dev/null -X PATCH -H 'Content-Type: application/json' \
  -d "{\"planting_date\": \"$planted\"}" "http://127.0.0.1:$REGISTRY_PORT/v1/plots/$NORTH_BLOCK_ID"
echo "North block planted on $planted"

cd "$ROOT/services/weather-service"
PROVIDER_BASE_URL="http://127.0.0.1:$FAKE_PORT/v1/forecast" PROVIDER_API_KEY= PROVIDER_TIMEOUT_SECONDS=3 \
  PROVIDER_RETRIES=2 FORECAST_FRESH_HOURS=3 FORECAST_MAX_STALE_HOURS=24 start weather \
  uv run --locked uvicorn main:app --host 127.0.0.1 --port "$WEATHER_PORT"
wait_for weather "http://127.0.0.1:$WEATHER_PORT/health"

cd "$ROOT/services/planner-service"
REGISTRY_URL="http://127.0.0.1:$REGISTRY_PORT" WEATHER_URL="http://127.0.0.1:$WEATHER_PORT" \
  REGISTRY_TIMEOUT_SECONDS=3 WEATHER_TIMEOUT_SECONDS=12 start planner \
  uv run --locked uvicorn main:app --host 127.0.0.1 --port "$PLANNER_PORT"
wait_for planner "http://127.0.0.1:$PLANNER_PORT/health"

cd "$ROOT/services/frontend"
echo "Building the frontend..."
npm run build > "$STACK_DIR/frontend-build.log" 2>&1 || { tail -n 30 "$STACK_DIR/frontend-build.log" >&2; stop_all; exit 1; }
REGISTRY_URL="http://127.0.0.1:$REGISTRY_PORT" WEATHER_URL="http://127.0.0.1:$WEATHER_PORT" \
  PLANNER_URL="http://127.0.0.1:$PLANNER_PORT" start frontend \
  npm run start -- --port "$FRONTEND_PORT"
wait_for frontend "http://127.0.0.1:$FRONTEND_PORT/"

if [ -n "${CI:-}" ]; then
  echo "Stack is up."
  exit 0
fi
echo "Stack is up. Run the test in another terminal; Ctrl+C here stops everything."
wait
