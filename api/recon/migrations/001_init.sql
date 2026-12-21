-- Runs, what they found, the actions drafted for them, and every human decision.
-- JSON columns hold the pydantic models as-is; the plain columns are what we query on.

CREATE TABLE runs (
    id          TEXT PRIMARY KEY,
    customer    TEXT NOT NULL,
    source      TEXT NOT NULL,          -- "portal:demo-week" or "import:<id>"
    period      TEXT NOT NULL,          -- as-of date of the data
    status      TEXT NOT NULL,          -- complete | incomplete
    started_at  TEXT NOT NULL,
    data        TEXT NOT NULL           -- RunRecord JSON (summary, failed sources, writer)
);
CREATE INDEX runs_by_customer ON runs (customer, started_at);

CREATE TABLE discrepancies (
    run_id      TEXT NOT NULL REFERENCES runs (id),
    id          TEXT NOT NULL,          -- "<kind>:<key>", stable across re-runs
    kind        TEXT NOT NULL,
    money_at_risk_paise INTEGER NOT NULL,
    data        TEXT NOT NULL,          -- Discrepancy JSON
    explanation TEXT,                   -- Explanation JSON
    PRIMARY KEY (run_id, id)
);

-- One action per (customer, source, period, discrepancy). Re-running a period finds the
-- existing row instead of drafting a second one.
CREATE TABLE actions (
    id             TEXT PRIMARY KEY,
    scope          TEXT NOT NULL,       -- "<customer>/<source>/<period>"
    discrepancy_id TEXT NOT NULL,
    status         TEXT NOT NULL,
    data           TEXT NOT NULL,       -- Action JSON
    UNIQUE (scope, discrepancy_id)
);

CREATE TABLE approvals (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id TEXT NOT NULL REFERENCES actions (id),
    reviewer  TEXT NOT NULL,
    decision  TEXT NOT NULL,            -- approved | rejected | edited
    note      TEXT,
    at        TEXT NOT NULL
);

CREATE TABLE outbox (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id TEXT NOT NULL UNIQUE REFERENCES actions (id),
    data      TEXT NOT NULL,
    at        TEXT NOT NULL
);

CREATE TABLE audit (
    seq  INTEGER PRIMARY KEY,
    data TEXT NOT NULL                  -- AuditEntry JSON, hash-chained
);

CREATE TABLE imports (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    report     TEXT NOT NULL,           -- what was accepted and which rows were rejected
    data       TEXT NOT NULL            -- parsed records, so the import can be re-run
);
