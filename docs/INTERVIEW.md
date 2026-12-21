# Interview questions

Questions I would expect about this project, with short answers grounded in the code. 1 to 12 are about the engine and the agent; 13 to 18 are about running it (deploy, incidents, MCP). File paths point to where the answer lives.

### 1. Why is the matching engine plain Python and not the model?

Matching is deterministic and the answer has to be right to the paisa. `api/recon/engine.py` takes typed records and the customer config and returns every mismatch with expected, actual and money at risk in integer paise. It is unit-tested and scored by the eval. The model only writes the explanation and the draft message. If I let a model match, I could not promise the same answer twice.

### 2. How do you stop the model from inventing an amount?

Two ways. `draft_action` takes only a discrepancy id (`DiscrepancyArgs` in `api/recon/tools.py`), so there is no amount parameter to fill in; the amount is copied from the engine's result. Second, `guardrails.check_text_amounts` reads every rupee amount in the model's text and checks it against the amounts the tools produced for that mismatch. If one is unknown, the text is replaced by a template and a guardrail entry goes to the audit log. The eval has a writer that invents amounts on purpose; 30 of its outputs were blocked and the money error stayed at 0.

With a real model it does happen, rarely. I ran the dev and blind sets with `gemini-3.5-flash-lite` writing all the text: 2 of 120 replies quoted an amount no tool produced. One rounded ₹991.48 to ₹1,000.00, the other wrote ₹351.39 for ₹318.39. Both read like fine sentences. The guardrail blocked both, so 0 reached a user, and a test replays the second one offline.

Weak spot: a bare number like `1299.00` with no rupee sign or comma grouping is not caught.

### 3. What happens when a source is down?

`get_with_retry` in `api/recon/connectors/clients.py` retries timeouts, dropped connections, 5xx and short pages three times with backoff, then raises `SourceError`. The agent records which source failed and the engine skips every check that needs it (`CHECKS_NEEDING` in `api/recon/agent.py`). The run is saved as `incomplete`, the orders that could not be checked are counted as unchecked, and none of them is reported as money at risk. Without this, a gateway outage would show every prepaid order as "no payment captured" and the dashboard would claim lakhs at risk. Tests: `api/tests/test_sources.py`. Demo: Settings, Simulate outage.

### 4. Re-running the same week: why does it not create duplicate disputes?

Each mismatch id is `<kind>:<key>`, the same on every run. Actions are stored per scope (customer, source, period) with `UNIQUE (scope, discrepancy_id)` in `api/recon/migrations/001_init.sql`. `ActionStore.submit` finds the existing row first. An approved, rejected or edited action is left alone; an untouched pending one takes the latest numbers. `api/tests/test_persistence.py` runs a period twice and checks this, and checks it again after reopening the database.

### 5. How do you onboard a second customer?

Write one YAML file in `config/customers/`: commission per category, gateway fee, GST, TCS and TDS rates, SLA days, approval threshold, which action types always need a person, write-off tolerance, and SKU prefixes. `CustomerConfig` in `api/recon/config.py` validates it when the API starts, so a typo in a rate fails at boot, not during a run. `kesar-home.yaml` is the second customer, with different rates, SLA, threshold and tolerance. `api/tests/test_customers.py` runs it with no code change, and the eval scores its dataset.

What a config cannot do: a new portal format or a new kind of mismatch still needs code.

### 6. What would you change for a bank or a hospital?

- Login and roles. Today the reviewer is a name typed into a field. I would put SSO in front, and require two different people above a second threshold.
- Data stays in their network. Demo mode already sends nothing out. With a model, only one mismatch's facts are sent (`OpenAIWriter._facts`: kind, ids, formatted amounts, which sources). For a bank I would point the writer at a model they host, or keep the template writer.
- The audit log is a hash chain in SQLite. I would also ship each entry to their log store (append-only, outside the app's control) so the app cannot rewrite its own history.
- Postgres instead of SQLite, with backups and point-in-time restore.
- A change process for the config file: rates are reviewed and versioned like code, and each run stores which config it used.

### 7. What does it cost to run?

In demo mode, nothing beyond a small server. With OpenAI on, each mismatch costs two short completions (explain and draft). A week with 15 mismatches is 30 calls with `gpt-4o-mini`, a few thousand tokens in total. I did not measure a bill because I did not run the model path in this build. The engine and the database cost nothing per run.

### 8. How does it scale?

Today one process runs one reconciliation at a time (`RUN_LOCK` in `api/recon/main.py`) on one SQLite file. That is fine for one brand doing weekly runs over a few thousand orders. For many customers I would run one job per customer from a queue, move to Postgres, and stream portal pages instead of holding a week in memory. The engine works per order, so it splits by order id if a week is too large for one process.

### 9. How do you know the engine is right?

Three layers. Unit tests (`api/tests/`, 91 tests) cover money parsing, rounding, refund pairing, fee math and the approval gate. The dev eval has three generated datasets whose truth is written by the generator from the deltas it injects (not by the engine), plus a small hand-written week for the second customer. The blind set has 12 cases written by someone who never saw the code. It scored 6/12 on the first run; the fixes it pushed are general (duplicate store orders, captured payment for a cancelled order, combined payouts, split refunds) and it now scores 12/12. Three deliberately broken builds (`make eval BUG=...`) must each fail the eval, and do.

### 10. What did the blind set teach you?

That my seeded data shared my assumptions. I had never generated a duplicate store order, a refund split into two parts, or a payout that pays two settlements at once, so the engine had no check for them. It also showed that some "right answers" are policy: whether a 1 paisa rounding difference is a dispute or a write-off, and whether every customer refund needs a person. Those became per-customer settings instead of code.

### 11. Real export files: what happens with a bad file?

`api/recon/imports.py` detects each CSV by its header row (Razorpay payments, refunds and settlements, Shopify orders, the marketplace report and payouts). A missing required column means the file is not recognised. Each bad row is listed with its line number and reason (unreadable money, a payment with no order reference, a SKU with no category). Any source with a bad row or a missing file is treated as failed, and the run is incomplete, the same path as an outage. I chose not to skip bad rows silently, because a skipped refund row turns into a false "refund not processed" dispute.

### 12. What would you change next?

- Reconcile the Razorpay settlements file against the bank, by UTR. It is parsed today but not matched.
- Shopify exports have one refunded total per order, not each refund with its date. Real Shopify refunds need its API or the transactions export.
- Recorded model responses so the OpenAI path runs in the eval offline.
- A "config version" column on each run.
- Retry the run automatically when a source comes back, instead of waiting for a person to press Run again.

## Running it

### 13. How do you deploy it at a customer, and why not Kubernetes?

One VM, three processes: `recon-api` (uvicorn, one worker), `recon-web` (Next.js standalone) and nginx in front, all installed by `deploy/install.sh` with systemd units and a nightly backup cron. A weekly reconciliation for one brand is a few seconds of work and a database of a few hundred KB. Kubernetes would add more moving parts than the app has. Docker and compose files exist for a customer that runs containers. I verified the native path with `make deploy-local` and its smoke test; I did not have an Ubuntu VM or a Docker daemon, so `install.sh` and the image were not run.

### 14. How do upgrades and rollbacks work?

Each upgrade is a new folder under `/opt/recon-agent/releases/` and a symlink switch. `install.sh` backs up the database first, restarts, and waits for `/api/ready`. If ready fails, it switches the symlink back on its own. Migrations are additive, so the previous release can still read the database. Data rollback is separate and deliberate: stop the API, `python -m recon.backup restore <file>`, which checks the backup first and keeps the current file aside. I ran the backup and restore commands locally and pasted the output in `docs/RUNBOOK.md`.

### 15. How would you know something is wrong before the customer does?

`/api/metrics` in Prometheus format and five alert rules in `deploy/prometheus/alerts.yml`: a source failing in the latest run, a rejected credential, no run for 8 days, approvals piling up (more than 10, or the oldest older than 3 days), and the database being unreadable. Metrics are read from SQLite on each scrape, so they are right after a restart. Logs are one JSON object per line with a request id that also goes to the portals, so one grep follows a request end to end.

### 16. Tell me about an incident.

A drill, written up in `docs/POSTMORTEM-2026-12-drill.md`. I broke four things on purpose. The worst finding was an expired gateway key: it looked exactly like a gateway outage, same metric, same alert, and the reason said only "HTTP 401". Someone on call would have waited for the outage to end. Now failures carry a kind, a 401 says which env var to rotate, and it pages straight away. The second was a damaged database that still passed `/api/ready`, which is the check the upgrade script trusts. Now the API refuses to start on a damaged file and ready runs an integrity check.

### 17. Why does the MCP server not let the assistant approve anything?

Approving a dispute sends a claim for money to a marketplace or a gateway. That is a decision a named person at the customer has to own, and the audit log records who it was. The MCP tools (`mcp/recon_mcp.py`) can list, read, explain and show the drafted action. The API routes behind them (`api/recon/agent_api.py`) are GET only and never start a run, and the test checks that. If an assistant could approve, the prompt becomes the approval process, and a prompt injection in a mismatch's evidence could move money.

### 18. How is the MCP server secured?

It refuses to start without `RECON_MCP_TOKEN`, and the API refuses the `/api/agent` routes unless the bearer token matches `RECON_READ_TOKEN` (compared in constant time). With no token configured on the API, those routes are off (503). The token can only read. The weak spot: the dashboard itself still has no login, so the token protects the assistant path, not the whole app. For a real customer, SSO in front of the dashboard comes first.
