// Same origin by default: next.config.ts rewrites /api/* to the FastAPI service.
// Set NEXT_PUBLIC_API_URL only to call the API directly from the browser.
export const API = process.env.NEXT_PUBLIC_API_URL ?? "";

export const LIVE_URL = "https://recon-agent-eosin.vercel.app";

export type Evidence = { source: "store" | "marketplace" | "gateway" | "contract"; ref: string; fields: Record<string, string | number | null> };

export type Action = {
  id: string;
  run_id: string;
  discrepancy_id: string;
  type: "raise_dispute" | "mark_refund" | "flag_for_finance";
  counterparty: string;
  amount_paise: number;
  amount_source: string;
  message: string;
  message_source: string;
  requires_approval: boolean;
  approval_reason: string;
  status: "drafted" | "pending_approval" | "approved" | "rejected" | "executed";
  created_at: string;
  reviewed_by: string | null;
  review_note: string | null;
  executed_at: string | null;
  edits: { by: string; at: string; field: string; before: string | number; after: string | number }[];
};

export type Discrepancy = {
  id: string;
  kind: string;
  key: string;
  order_id: string | null;
  title: string;
  expected_paise: number | null;
  actual_paise: number | null;
  money_at_risk_paise: number;
  evidence: Evidence[];
  explanation: { text: string; source: string; blocked_amounts_paise: number[]; fallback_reason?: string | null } | null;
  action: Action | null;
};

export type SourceFailure = { source: "store" | "gateway" | "marketplace"; reason: string; attempts: number };

export type Run = {
  run_id: string;
  as_of: string;
  writer: string;
  dataset: string;
  customer: string;
  started_at: string;
  status: "complete" | "incomplete";
  failed_sources: SourceFailure[];
  summary: {
    orders_total: number;
    orders_matched: number;
    orders_pending: number;
    orders_unchecked: number;
    discrepancies: number;
    money_at_risk_paise: number;
    checked_paise: number;
    pending_approval: number;
    by_kind: { kind: string; label: string; count: number; money_at_risk_paise: number }[];
  };
  discrepancies: Discrepancy[];
};

export type RunListItem = {
  run_id: string;
  source: string;
  as_of: string;
  status: Run["status"];
  started_at: string;
  money_at_risk_paise: number;
  failed_sources: string[];
};

export type Outage = { source: SourceFailure["source"] | null; mode: "down" | "partial" | "timeout" | null };

export type Health = {
  llm_mode: string;
  llm?: { mode: "demo" | "live"; provider: string | null; model: string | null };
  public_demo?: boolean;
  dataset: string;
  customer: string;
  customer_name: string;
  outage: Outage;
};

// Who wrote a piece of text: "demo" (rule-based), "live: <model>", or "fallback" (template after the
// live model was skipped, failed or quoted an amount no tool produced).
export function writerLabel(source: string): { label: string; tone: "demo" | "live" | "fallback" } {
  if (source.startsWith("live")) return { label: source, tone: "live" };
  if (source === "fallback") return { label: "demo fallback", tone: "fallback" };
  if (source === "openai") return { label: "live: openai", tone: "live" };
  return { label: "demo", tone: "demo" };
}

export type CustomerConfig = {
  slug: string;
  name: string;
  gateway_fee_bps: number;
  gst_on_fees_bps: number;
  payment_order_note_key: string;
  commission_bps: Record<string, number>;
  shipping_fee_paise: number;
  product_gst_bps: number;
  settlement_sla_days: number;
  payout_grace_days: number;
  tcs_bps: number;
  tds_bps: number;
  approval_threshold_paise: number;
  always_approve: Action["type"][];
  writeoff_tolerance_paise: number;
  sku_categories: Record<string, string>;
};

export type FileReport = {
  name: string;
  kind: string | null;
  rows: number;
  accepted: number;
  error: string | null;
  bad_rows: { file: string; line: number; error: string }[];
};
export type ImportReport = { import_id: string; as_of: string; files: FileReport[]; failed_sources: Record<string, string> };

export const SOURCE_NAME: Record<SourceFailure["source"], string> = {
  store: "Store OMS",
  gateway: "Payment gateway",
  marketplace: "Marketplace",
};

export type AuditEntry = {
  seq: number;
  at: string;
  run_id: string | null;
  actor: string;
  event: string;
  tool: string | null;
  input: Record<string, unknown> | null;
  output: Record<string, unknown> | null;
  detail: string | null;
  duration_ms: number | null;
  hash: string;
};

// Public demo only. Serverless instances do not share a database, so the browser keeps a short journal of the
// decisions it made and sends it with each request; an instance replays the ones it has not seen (api/recon/main.py).
// The API ignores it outside the public demo.
const JOURNAL_KEY = "recon-demo-journal";
const JOURNALED = [/^POST \/api\/actions\/[^/]+\/(approve|reject)$/, /^PATCH \/api\/actions\/[^/]+$/, /^POST \/api\/demo\/outage$/];
type JournalEntry = { id: string; method: string; path: string; body: unknown };

function readJournal(): JournalEntry[] {
  if (typeof window === "undefined") return [];
  try {
    return JSON.parse(window.sessionStorage.getItem(JOURNAL_KEY) ?? "[]");
  } catch {
    return [];
  }
}

function journalHeader(entries: JournalEntry[]): string {
  const bytes = new TextEncoder().encode(JSON.stringify(entries));
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const method = (init?.method ?? "GET").toUpperCase();
  const journal = readJournal();
  const op = JOURNALED.some((r) => r.test(`${method} ${path}`)) ? { id: crypto.randomUUID(), method, path } : null;
  const extra: Record<string, string> = {};
  let recent = journal;
  while (recent.length && journalHeader(recent).length > 6000) recent = recent.slice(1); // stay well under header limits
  if (recent.length) extra["X-Demo-Journal"] = journalHeader(recent);
  if (op) extra["X-Demo-Op"] = op.id;
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: isForm ? { ...extra, ...(init?.headers ?? {}) } : { "Content-Type": "application/json", ...extra, ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  if (op && typeof window !== "undefined") {
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : null;
    window.sessionStorage.setItem(JOURNAL_KEY, JSON.stringify([...journal, { ...op, body }].slice(-20)));
  }
  return res.json();
}

const inrFormat = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });

export function inr(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "-";
  return inrFormat.format(paise / 100);
}

export function rupeesToPaise(text: string): number | null {
  const clean = text.replace(/[₹,\s]/g, "");
  const m = /^(\d+)(?:\.(\d{1,2}))?$/.exec(clean);
  if (!m) return null;
  return Number(m[1]) * 100 + Number((m[2] ?? "0").padEnd(2, "0"));
}

export function paiseToRupeeInput(paise: number): string {
  return `${Math.floor(paise / 100)}.${String(paise % 100).padStart(2, "0")}`;
}

export const ACTION_LABEL: Record<Action["type"], string> = {
  raise_dispute: "Raise dispute",
  mark_refund: "Mark refund",
  flag_for_finance: "Flag for finance",
};

export function fieldLabel(key: string): string {
  return key.replace(/_paise$/, "").replace(/_bps$/, "").replace(/_/g, " ");
}

export function fieldValue(key: string, value: string | number | null): string {
  if (value === null) return "none";
  if (key.endsWith("_paise") && typeof value === "number") return inr(value);
  if (key.endsWith("_bps") && typeof value === "number") return `${(value / 100).toFixed(2)}%`;
  return String(value);
}
