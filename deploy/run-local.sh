#!/usr/bin/env bash
# make deploy-local: build and run the production setup on this machine, without Docker.
# Same processes as the VM (uvicorn with no reload and no access log, Next.js standalone
# server.js), same env file template, its own database under var/deploy-local/.
# Runs the smoke test once both are up, then stays in the foreground. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

# Ports from the caller win over the env template, which is sourced later.
CALLER_API_PORT="${API_PORT:-8201}"
CALLER_WEB_PORT="${WEB_PORT:-3201}"
API_PORT="$CALLER_API_PORT"
WEB_PORT="$CALLER_WEB_PORT"
DATA="${RECON_DATA_DIR:-$ROOT/var/deploy-local}"

for port in "$API_PORT" "$WEB_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "port $port is already in use. Pick others: make deploy-local API_PORT=8202 WEB_PORT=3202" >&2
    exit 1
  fi
done

echo "== build: python deps"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt

echo "== build: web (standalone, API at http://127.0.0.1:$API_PORT)"
(cd web && [ -d node_modules ] || npm ci --no-audit --no-fund)
(cd web && NEXT_STANDALONE=1 NEXT_PUBLIC_API_URL="http://127.0.0.1:$API_PORT" npm run build >/dev/null)
rm -rf web/.next/standalone/.next/static web/.next/standalone/public
cp -r web/.next/static web/.next/standalone/.next/static
cp -r web/public web/.next/standalone/public

echo "== env: deploy/recon.env.template with local paths and ports"
mkdir -p "$DATA/backups"
set -a
# shellcheck disable=SC1091
. deploy/recon.env.template
set +a
API_PORT="$CALLER_API_PORT"
WEB_PORT="$CALLER_WEB_PORT"
export API_PORT WEB_PORT RECON_DB="$DATA/recon.db" RECON_BACKUP_DIR="$DATA/backups" \
  MOCK_BASE_URL="http://127.0.0.1:$API_PORT/mock" \
  WEB_ORIGINS="http://localhost:$WEB_PORT,http://127.0.0.1:$WEB_PORT"

if [ -f "$RECON_DB" ]; then
  echo "== upgrade: backing up the existing database first"
  (cd api && "$ROOT/.venv/bin/python" -m recon.backup create --db "$RECON_DB" --dir "$RECON_BACKUP_DIR")
fi

echo "== start: API on 127.0.0.1:$API_PORT, web on 127.0.0.1:$WEB_PORT (logs in $DATA/*.log)"
(cd api && exec "$ROOT/.venv/bin/uvicorn" recon.main:app --host 127.0.0.1 --port "$API_PORT" \
  --no-access-log --proxy-headers >>"$DATA/api.log" 2>&1) &
API_PID=$!
(cd web/.next/standalone && PORT="$WEB_PORT" HOSTNAME=127.0.0.1 NODE_ENV=production exec node server.js \
  >>"$DATA/web.log" 2>&1) &
WEB_PID=$!
stop() { kill $API_PID $WEB_PID 2>/dev/null || true; wait 2>/dev/null || true; echo "stopped"; }
trap stop EXIT
trap 'exit 0' INT TERM

API_PORT="$API_PORT" WEB_PORT="$WEB_PORT" bash deploy/smoke.sh
echo "running: dashboard http://127.0.0.1:$WEB_PORT/app  API http://127.0.0.1:$API_PORT/api/health (Ctrl-C stops)"
wait
