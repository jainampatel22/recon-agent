#!/usr/bin/env bash
# Smoke test a running deployment. Exits non-zero on the first failed check.
#   API_PORT=8201 WEB_PORT=3201 bash deploy/smoke.sh
#   API=http://my-vm WEB=http://my-vm bash deploy/smoke.sh     (through nginx)
set -euo pipefail
API="${API:-http://127.0.0.1:${API_PORT:-8201}}"
WEB="${WEB:-http://127.0.0.1:${WEB_PORT:-3201}}"
fail() { echo "SMOKE FAIL: $*" >&2; exit 1; }
ok() { echo "  ok  $*"; }

for _ in $(seq 1 60); do
  curl -fsS "$API/api/ready" >/dev/null 2>&1 && curl -fsS -o /dev/null "$WEB/" 2>/dev/null && break
  sleep 1
done

echo "smoke test: API $API, web $WEB"
ready="$(curl -fsS "$API/api/ready")" || fail "/api/ready did not answer 200"
ok "/api/ready $ready"

run="$(curl -fsS -X POST -H 'Content-Type: application/json' -H 'X-Request-ID: smoke-run' -d '{"source":"portal"}' \
  "$API/api/runs")" || fail "POST /api/runs failed"
echo "$run" | grep -q '"status":"complete"' || fail "run was not complete: $(echo "$run" | head -c 300)"
ok "POST /api/runs complete, $(echo "$run" | grep -o '"discrepancies":[0-9]*' | head -1)"

health="$(curl -fsS "$API/api/health")" || fail "/api/health did not answer 200"
echo "$health" | grep -q '"db":"ok"' || fail "health: $health"
echo "$health" | grep -q '"status":"ok"' || fail "health not ok after a complete run: $health"
ok "/api/health status ok, db ok, last run fresh"

metrics="$(curl -fsS "$API/api/metrics")" || fail "/api/metrics failed"
for m in recon_runs_total recon_mismatches recon_money_at_risk_paise recon_approvals_pending recon_db_up; do
  echo "$metrics" | grep -q "^$m" || fail "metric $m missing"
done
ok "/api/metrics has runs, mismatches, money at risk, approvals, db_up"

rid="$(curl -fsS -D - -o /dev/null -H 'X-Request-ID: smoke-42' "$API/api/config" | tr -d '\r' \
  | awk -F': ' 'tolower($1)=="x-request-id"{print $2}')"
[ "$rid" = "smoke-42" ] || fail "request id not echoed (got '$rid')"
ok "X-Request-ID echoed"

for path in / /app /app/approvals; do
  code="$(curl -s -o /dev/null -w '%{http_code}' "$WEB$path")"
  [ "$code" = 200 ] || fail "web $path returned $code"
  ok "web $path 200"
done
echo "smoke test passed"
