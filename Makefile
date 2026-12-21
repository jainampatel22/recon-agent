PY := $(CURDIR)/.venv/bin/python
# Ports: override per run, e.g. make demo API_PORT=8202 WEB_PORT=3202
API_PORT ?= 8201
WEB_PORT ?= 3201
# The browser calls /api/* on the web origin and Next forwards it to 127.0.0.1:$(API_PORT)
# (web/next.config.ts), so the web build follows API_PORT. CORS still allows the web origin.
WEB_ORIGINS ?= http://localhost:$(WEB_PORT),http://127.0.0.1:$(WEB_PORT)
export API_PORT WEB_PORT WEB_ORIGINS

.PHONY: setup test eval eval-live eval-live-report seed ingest api web build demo screenshots clean backup restore db-check deploy-local smoke mcp mcp-test

setup: .venv/.ok web/node_modules/.ok

.venv/.ok: requirements.txt requirements-dev.txt mcp/requirements.txt
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements-dev.txt
	touch $@

web/node_modules/.ok: web/package.json
	cd web && npm install --no-audit --no-fund
	touch $@

test: .venv/.ok
	cd api && $(PY) -m pytest -q

eval: .venv/.ok
	$(PY) evals/run_eval.py $(if $(BUG),--bug $(BUG))

# The eval with a real model writing (needs GEMINI_API_KEY or another key; slow, paced for a free tier).
eval-live: .venv/.ok
	$(PY) evals/run_live_eval.py $(if $(RETRY),--retry-failed)

# Rebuild the live-model report from the recorded replies in evals/results/live-calls.jsonl. No key, no network.
eval-live-report: .venv/.ok
	LIVE_EVAL_MODEL=$${LIVE_EVAL_MODEL:-gemini-3.5-flash-lite} $(PY) evals/run_live_eval.py --report

# Reconcile a folder of real export CSVs: make ingest DIR=fixtures/real-shapes AS_OF=2026-12-14
ingest: .venv/.ok
	cd api && $(PY) -m recon.ingest $(abspath $(DIR)) $(if $(AS_OF),--as-of $(AS_OF))

# SQLite backups (online, safe while the API runs). Restore needs the API stopped.
backup: .venv/.ok
	cd api && $(PY) -m recon.backup create $(if $(RECON_DB),--db $(RECON_DB)) $(if $(BACKUP_DIR),--dir $(BACKUP_DIR))

restore: .venv/.ok
	cd api && $(PY) -m recon.backup restore $(abspath $(FILE)) $(if $(RECON_DB),--db $(RECON_DB))

db-check: .venv/.ok
	cd api && $(PY) -m recon.backup check $(if $(RECON_DB),--db $(RECON_DB))

seed: .venv/.ok
	cd api && $(PY) -m recon.seed

api: .venv/.ok
	cd api && $(CURDIR)/.venv/bin/uvicorn recon.main:app --host 127.0.0.1 --port $(API_PORT)

web: web/node_modules/.ok
	cd web && npm run build && npx next start -p $(WEB_PORT)

build: web/node_modules/.ok
	cd web && npm run build

demo: setup
	cd web && npm run build
	@echo "API on http://127.0.0.1:$(API_PORT)  dashboard on http://localhost:$(WEB_PORT)  (Ctrl-C stops both)"
	@bash -c 'cd api && $(CURDIR)/.venv/bin/uvicorn recon.main:app --host 127.0.0.1 --port $(API_PORT) & A=$$!; \
	  cd web && node_modules/.bin/next start -p $(WEB_PORT) & W=$$!; \
	  trap "kill $$A $$W 2>/dev/null" INT TERM EXIT; wait'

# MCP server over stdio (read-only). Needs RECON_MCP_TOKEN, and the API running with the same RECON_READ_TOKEN.
mcp: .venv/.ok
	RECON_API_URL=$${RECON_API_URL:-http://127.0.0.1:$(API_PORT)} $(PY) mcp/recon_mcp.py

# Starts the MCP server as a subprocess and calls every tool over stdio.
mcp-test: .venv/.ok
	cd api && $(PY) -m pytest -q tests/test_mcp.py

# Production setup on this machine (no Docker): standalone web build, uvicorn without reload,
# env from deploy/recon.env.template, database in var/deploy-local/. Runs the smoke test, then stays up.
deploy-local:
	bash deploy/run-local.sh

# Smoke test any running deployment (make demo or make deploy-local).
smoke:
	bash deploy/smoke.sh

# Needs make demo running. Set CHROMIUM_PATH to use an existing Chromium.
screenshots: setup
	cd web && node scripts/screenshots.mjs

clean:
	rm -rf .venv web/node_modules web/.next var
