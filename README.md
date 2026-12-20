# recon-agent

An operations agent that reconciles store orders, marketplace settlements and payment gateway transactions for an Indian D2C brand, and that a finance team can trust with money.

**Reference build for a fictional customer.** "Neelgiri Threads" is made up. All data is seeded by a script in this repo. No real company, user count or revenue is implied.

![Landing page](docs/landing-hero.png)

![Dashboard overview](docs/dashboard-overview.png)

## The customer problem

Neelgiri Threads sells cotton apparel on its own store (paid through a Razorpay-like gateway) and on one marketplace. Every week someone in ops downloads three things and matches them by hand in a spreadsheet:

- the store order export (JSON, rupee strings, ISO timestamps)
- the gateway payment and refund log (amounts in paise, unix timestamps, raw webhook rows)
- the marketplace settlement report (CSV with "1,234.50" amounts and 02-Dec-2026 dates) and its payout register (DD/MM/YYYY dates)

What goes wrong in a normal week: partial refunds keyed wrong, gateway fees above the contracted rate, TCS and TDS deducted at old rates, a commission slab applied to the wrong category, a settlement that skips an order, a payout that never lands, a payout that is short, and webhook replays that double count a payment. Each one is small. Together they are real money, and nobody has time to chase them.

## Constraints I designed for

- **Money must be exact.** Integer paise everywhere. No floats. Rounding rules are written down and tested.
- **The model must not decide amounts.** It can explain and draft. It cannot set or change a number.
- **Risky actions need a person.** Every dispute and every action above a threshold waits for approval.
- **Everything is auditable.** Every tool call, guardrail decision, approval, edit and execution is logged, and the log is tamper evident.
- **Runs offline.** A reviewer can clone it and run it with no API key, and the eval runs in CI.

## What I built

- **Mock partner portals** (FastAPI) that serve seeded data in each portal's own format, with pagination.
- **Connectors** that page through each portal and turn its format into typed records. This is the only place rupee strings become paise.
- **A deterministic matching engine** that checks 13 kinds of discrepancy and returns expected amount, actual amount, money at risk and the evidence rows from every source.
- **An agent with typed tools**: `fetch_orders`, `fetch_settlements`, `fetch_payments`, `match`, `explain_mismatch`, `draft_action`. Each tool has a pydantic input and output model and every call is logged.
- **Guardrails**: `draft_action` takes only a discrepancy id, so there is no way to pass it an amount. Any amount quoted in model text is checked against the numbers the tools produced, and text with an unknown amount is replaced by a template. One `execute` function is the only way into the outbox, and it refuses unapproved risky actions.
- **A Next.js app** with two parts. A landing page at `/` explains the build and shows the latest eval numbers. The dashboard at `/app` has the summary, each mismatch with evidence from each source and a plain-language explanation, an approval queue (approve, reject, edit), the audit log with a hash chain check, and the eval results.
- **An eval harness** with three seeded datasets, ground truth, and three seeded bugs that the eval must catch.

| Mismatch detail, after approval | Approval queue |
|---|---|
| ![Mismatch detail](docs/mismatch-detail.png) | ![Approval queue](docs/approvals.png) |

| Audit log, filtered to approvals | Evals on the landing page |
|---|---|
| ![Audit log](docs/audit-log.png) | ![Evals section](docs/landing-evals.png) |

| Landing on a phone | Dashboard on a phone |
|---|---|
| ![Mobile landing](docs/landing-mobile.png) | ![Mobile dashboard](docs/dashboard-mobile.png) |

### Routes

| Route | What it shows |
|---|---|
| `/` | Landing page: the problem, how it works, guardrails, eval numbers, how to run it, architecture |
| `/app` | Overview: orders matched, mismatches, money at risk, waiting for approval, where the money is, mismatch table |
| `/app/mismatches` | All mismatches with filters by kind, status and text |
| `/app/mismatches/[id]` | Expected, actual and at risk from the engine, the explanation, evidence rows from each source, and the drafted action with approve, reject and edit |
| `/app/approvals` | Actions waiting for a person, and the ones already decided or auto-run |
| `/app/audit` | Every audit entry, newest first, with event and actor filters and the hash chain check |
| `/app/evals` | The latest `make eval` results and seeded bug checks |

The eval numbers on `/` and `/app/evals` are not typed by hand. `make eval` writes them to `web/lib/eval-latest.json`, and the pages read that file at build time.

## Architecture

```mermaid
flowchart LR
  subgraph Portals["Partner portals (mocked)"]
    S[Store OMS<br/>JSON]
    G[Gateway<br/>webhook log]
    M[Marketplace<br/>CSV + payouts]
  end
  subgraph API["FastAPI service"]
    C[Connectors<br/>normalise to paise]
    T[Typed tools]
    E[Matching engine<br/>all money math]
    W[Writer<br/>OpenAI or rule-based]
    GR[Amount guardrail]
    A[Approval gate<br/>+ outbox]
    L[(Audit log<br/>hash chained)]
  end
  UI[Next.js dashboard]
  Human((Finance reviewer))

  S & G & M --> C --> T
  T --> E
  T --> W --> GR
  E -- amounts --> A
  GR -- words --> A
  T -. every call .-> L
  A -. every decision .-> L
  UI <--> API
  Human -- approve / reject / edit --> UI
```

The plan is fixed: fetch the three sources, match, then explain and draft an action for each discrepancy. The engine owns the numbers, the writer owns the words, and the approval gate owns the risk.

## Discrepancies the engine checks

| Kind | Sources compared | Money at risk |
|---|---|---|
| Prepaid order with no captured payment | store, gateway | order value |
| Captured amount differs from order value | store, gateway | the difference |
| Duplicate gateway webhook entry | gateway | zero (deduplicated, flagged for ledger cleanup) |
| Gateway fee above contracted rate | gateway, contract | fee plus GST overcharge |
| Refund promised but not processed | store, gateway | refund owed to customer |
| Refund amount differs between store and gateway | store, gateway | the difference |
| Gateway refund with no store record | store, gateway | refund amount |
| Marketplace commission at wrong rate | store, marketplace, contract | commission plus GST overcharge |
| TCS deducted differs from expected (0.5% of taxable value) | marketplace, contract | the difference |
| TDS u/s 194-O differs from expected (0.1% of taxable value) | marketplace, contract | the difference |
| Marketplace settlement past SLA | store, marketplace | expected net settlement |
| Settled payout never received | marketplace report, payout register | reported net |
| Payout received is short of settlement | marketplace report, payout register | the shortfall |

Contract rates live in `api/recon/contract.py`. They are the scenario's terms, not advice on current tax law.

## Key decisions and trade-offs

- **Engine first, model second.** Matching is a solved, deterministic problem. Putting it in plain Python makes it testable to the paisa and lets the model do what it is good at, which is writing.
- **No amount parameter on `draft_action`.** I could have validated a model-supplied amount. Removing the parameter is simpler and cannot be argued around.
- **Text guardrail by allow-list.** Any rupee amount in model text must appear in that discrepancy's tool results. If not, the text is replaced by the template and the block is logged. This is strict, and it will sometimes reject a harmless sentence. For money, I prefer that.
- **Low-risk actions run on their own.** A ledger flag under the threshold does not need a person. Disputes always do. The threshold is one env var.
- **Duplicates carry zero money at risk.** No cash is lost. The risk is a wrong ledger, so I flag it for finance instead of inflating the number on the dashboard.
- **Hash-chained audit log.** Cheap to build and it makes "who approved this" a fact you can check.
- **Mock portals are real HTTP services.** Connectors page through them the same way they would at a customer, so swapping in a real portal is a connector change, not an agent change.
- **Fixed plan instead of a free agent loop.** The order of steps never changes in this job, so letting a model choose tools adds risk without adding value. The tools are still typed and schema-described, so a planner could be added later.

## Eval results

Three seeded datasets with known ground truth: `demo-week` (80 orders, 15 discrepancies across all 13 kinds), `dense` (160 orders, 36 discrepancies), and `clean` (70 orders, partial refunds and pending settlements but zero discrepancies, to catch false positives). A fourth row reruns `demo-week` with a writer that invents amounts, to prove the guardrail blocks it.

Pass means precision and recall of 1.0, money error of exactly 0 paise, zero unapproved actions executed, every explanation quoting only tool-produced amounts, and a valid audit chain.

```
$ make eval
Clean build

| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | money error (paise) | unapproved executed | text fidelity | audit chain | result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo-week | 15 | 15 | 1.000 | 1.000 | 14,075.28 | 14,075.28 | 0 | 0 | 100% | ok | PASS |
| dense | 36 | 36 | 1.000 | 1.000 | 25,085.91 | 25,085.91 | 0 | 0 | 100% | ok | PASS |
| clean | 0 | 0 | 1.000 | 1.000 | 0.00 | 0.00 | 0 | 0 | 100% | ok | PASS |
| demo-week + model inventing amounts | 15 | 15 | 1.000 | 1.000 | 14,075.28 | 14,075.28 | 0 | 0 | 100% | ok | PASS |

Guardrail blocked 30 model outputs that quoted amounts no tool produced.

Seeded bug checks (each broken build must FAIL the eval)

| RECON_BUG | failing datasets | worst precision | worst recall | max money error (paise) | unapproved executed | caught |
|---|---|---|---|---|---|---|
| ignore-tcs | 3/4 | 1.000 | 0.917 | 5284 | 0 | yes |
| double-count-refund | 4/4 | 0.000 | 1.000 | 1244500 | 0 | yes |
| skip-approval | 3/4 | 1.000 | 1.000 | 0 | 34 | yes |

Clean build: PASS. Seeded bugs caught: all.
```

One broken build on its own:

```
$ make eval BUG=ignore-tcs
RECON_BUG=ignore-tcs

| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | money error (paise) | unapproved executed | text fidelity | audit chain | result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo-week | 15 | 14 | 1.000 | 0.933 | 14,075.28 | 14,066.23 | 905 | 0 | 100% | ok | FAIL |
| dense | 36 | 33 | 1.000 | 0.917 | 25,085.91 | 25,033.07 | 5284 | 0 | 100% | ok | FAIL |
| clean | 0 | 0 | 1.000 | 1.000 | 0.00 | 0.00 | 0 | 0 | 100% | ok | PASS |
| demo-week + model inventing amounts | 15 | 14 | 1.000 | 0.933 | 14,075.28 | 14,066.23 | 905 | 0 | 100% | ok | FAIL |

Overall: FAIL
```

The ground truth is written by the generator (`api/recon/seed.py`) from the deltas it injects, with the contract rates restated there, so the eval does not grade the engine with the engine's own math.

Unit tests:

```
$ make test
24 passed, 1 warning in 0.44s
```

They cover parsing of portal money formats, rounding, each refund case, fee math to the paisa, return-line math, the approval gate, edits, the tamper check on the audit chain, and an API flow that proves a direct execute call on a pending dispute returns 409.

## How to run

Needs Python 3.11 or newer (I ran it on 3.15) and Node 22 or newer. No API key needed.

```
make demo
```

This creates `.venv`, installs the web app, builds it, and starts the API on http://127.0.0.1:8201 and the web app on http://localhost:3201. The landing page is at `/` and the dashboard is at http://localhost:3201/app. Ctrl-C stops both.

Other commands:

```
make test                      unit tests
make eval                      eval table plus seeded bug checks, writes web/lib/eval-latest.json
make eval BUG=skip-approval    run one broken build
make seed                      regenerate the datasets
make build                     production build of the web app
make screenshots               headless screenshots into docs/ (demo must be running)
```

`make screenshots` walks the main flow in headless Chromium: landing, Open dashboard, open a mismatch, approve it, then check the audit log shows the approval. It also refreshes `web/public/preview-overview.png`, the dashboard image on the landing page, so rebuild after it. If Playwright's own browser is not installed, point it at an existing one with `CHROMIUM_PATH=/path/to/chrome make screenshots`.

To let OpenAI write the explanations and drafts, set `DEMO_MODE=0` and `OPENAI_API_KEY` in the environment. Amounts still come only from the engine, and any model text that quotes an unknown amount is replaced and logged.

## Deploying at a customer

- **Shape.** `docker compose up --build` starts three services: `mocks` (stand-in portals), `api`, and `web`. At a customer I delete `mocks`, write connectors for their real store, gateway and marketplace accounts, and set `MOCK_BASE_URL` (or per-connector settings) to reach them.
- **Env.** Everything is in `.env.example`: `DEMO_MODE`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `APPROVAL_THRESHOLD_INR`, `AUDIT_PATH`, `WEB_ORIGINS`, `NEXT_PUBLIC_API_URL`. No secrets live in the repo.
- **Data residency.** Order, payment and settlement data stays inside the customer's network. In demo mode nothing leaves the machine. With OpenAI enabled, only the facts for one discrepancy (ids, formatted amounts, kind) are sent, never customer names, addresses or full exports. If that is not acceptable, keep `DEMO_MODE=1` or point the writer at a model hosted in India.
- **Audit.** The audit log is append-only JSONL on a volume (`/data/audit.jsonl`). Ship it to the customer's log store. Each entry carries the previous entry's hash.
- **Roll back.** Images are versioned. Roll back by redeploying the previous image tag. Because actions only go to an outbox and the engine is stateless, a rollback cannot leave a half-sent dispute. Approved actions already in the outbox are listed in the audit log.
- **Before go-live.** Run `make eval` against a sample of the customer's last month with hand-labelled truth, and do not switch on any outbound integration until precision and recall hold on their data.

## What I would do next

- Real connectors with credentials in a secret manager, and retries with idempotency keys.
- A bank statement source so payouts are confirmed by UTR against the bank, not only the payout register.
- COD remittance reconciliation against courier reports (COD orders are marked pending today).
- Reviewer login and roles, with two-person approval above a second threshold.
- Persist runs and actions in Postgres instead of memory.
- Recorded model responses for the OpenAI path so its eval runs offline too.

## Known gaps

- The approval queue has no login. The reviewer name is a text field.
- Runs and actions live in memory; restarting the API starts a fresh run. Only the audit log is written to disk.
- The amount guardrail checks rupee amounts with a currency marker or comma grouping. A bare number like 1299.00 in model text is not checked.
- The OpenAI path is implemented but was not exercised in this build because no key was used. The eval runs the rule-based writer and a deliberately bad writer.
- The marketplace format is one invented layout, not a copy of any real marketplace report.
- The eval numbers on the landing page are read at build time. After `make eval`, rebuild the web app to show new numbers.
- The reviewer chip in the dashboard header shows the name typed into the review field. It is not a signed-in user.

## Repo layout

```
api/recon/            engine, connectors, tools, guardrails, audit, API
api/tests/            pytest
evals/datasets/       seeded data + truth.json per dataset
evals/run_eval.py     scorer
web/app/page.tsx      landing page
web/app/app/          dashboard routes under /app
web/lib/eval-latest.json  numbers written by make eval
docs/                 screenshots
```
