"use client";
import { useEffect, useState } from "react";
import { FileCog, Unplug } from "lucide-react";
import { api, inr, SOURCE_NAME, type CustomerConfig, type Outage } from "@/lib/api";
import { ErrorBox, PageSkeleton, Panel, Pill } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

type ConfigResponse = { active: CustomerConfig; available: string[]; file: string };

const pct = (bps: number) => `${(bps / 100).toFixed(2)}%`;

function Rows({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="divide-y divide-line text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="grid grid-cols-[minmax(0,1fr)_auto] gap-4 px-5 py-2.5">
          <dt className="text-body">{k}</dt>
          <dd className="text-right font-mono tabular-nums text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function OutageSwitch() {
  const [outage, setOutage] = useState<Outage | null>(null);
  const [source, setSource] = useState<string>("gateway");
  const [mode, setMode] = useState<string>("down");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<Outage>("/api/demo/outage").then(setOutage).catch(() => setOutage(null));
  }, []);
  async function apply(next: { source: string | null; mode?: string }) {
    setBusy(true);
    try {
      setOutage(await api<Outage>("/api/demo/outage", { method: "POST", body: JSON.stringify(next) }));
      window.dispatchEvent(new Event("health-changed"));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="Simulate a source outage" description="Demo switch. Makes one mock portal fail, then run again from Overview to see an incomplete run." right={<Unplug size={15} className="text-muted" />}>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-muted">
          Source
          <select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)} className="mt-1 block rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink">
            {Object.entries(SOURCE_NAME).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
        </label>
        <label className="text-xs text-muted">
          Failure
          <select aria-label="Failure" value={mode} onChange={(e) => setMode(e.target.value)} className="mt-1 block rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink">
            <option value="down">Down (HTTP 503)</option>
            <option value="error">Server error (HTTP 500)</option>
            <option value="partial">Partial data</option>
            <option value="timeout">Timeout (slow, about 10 s)</option>
          </select>
        </label>
        <button disabled={busy} onClick={() => apply({ source, mode })} className="btn-primary btn-sm">Simulate outage</button>
        <button disabled={busy || !outage?.source} onClick={() => apply({ source: null })} className="btn-secondary btn-sm">Clear</button>
      </div>
      <p className="mt-4 text-sm text-body">
        Now:{" "}
        {outage?.source ? (
          <Pill tone="amber">{SOURCE_NAME[outage.source]} {outage.mode}</Pill>
        ) : (
          <Pill tone="green">all sources normal</Pill>
        )}
      </p>
      <p className="mt-3 text-xs leading-5 text-muted">
        Connectors retry timeouts, 5xx and partial pages three times with backoff, then give up. The run is marked incomplete, names the source, and skips every check that needs it.
      </p>
    </Panel>
  );
}

export default function SettingsPage() {
  const [cfg, setCfg] = useState<ConfigResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<ConfigResponse>("/api/config").then(setCfg).catch((e) => setError(e.message));
  }, []);
  const crumbs = [{ label: "Settings" }];
  if (error) return (<><PageHeader crumbs={crumbs} title="Settings" /><ErrorBox message={error} /></>);
  if (!cfg) return (<><PageHeader crumbs={crumbs} title="Settings" /><PageSkeleton kpis={0} /></>);
  const c = cfg.active;
  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title="Settings"
        subtitle={<>Customer terms, read-only. They live in <code className="rounded bg-white px-1.5 py-0.5 font-mono text-xs ring-1 ring-line">{cfg.file}</code> and are validated when the API starts.</>}
      />
      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title={c.name} description={`Active customer: ${c.slug}. Other configs: ${cfg.available.filter((s) => s !== c.slug).join(", ")}.`} right={<FileCog size={15} className="text-muted" />} flush>
          <div className="px-5 pt-4 eyebrow">Payment gateway</div>
          <Rows rows={[["Fee on captured amount", pct(c.gateway_fee_bps)], ["GST on fees, commission and shipping", pct(c.gst_on_fees_bps)], ["Order id key in payment notes", c.payment_order_note_key]]} />
          <div className="border-t border-line px-5 pt-4 eyebrow">Marketplace</div>
          <Rows rows={[
            ...Object.entries(c.commission_bps).map(([k, v]) => [`Commission: ${k}`, pct(v)] as [string, string]),
            ["Shipping fee per order", inr(c.shipping_fee_paise)],
            ["Product GST", pct(c.product_gst_bps)],
            ["Settlement SLA after delivery", `${c.settlement_sla_days} days`],
            ["Payout grace after settlement", `${c.payout_grace_days} days`],
          ]} />
          <div className="border-t border-line px-5 pt-4 eyebrow">Tax withheld</div>
          <Rows rows={[["TCS (GST s.52) on taxable value", pct(c.tcs_bps)], ["TDS (s.194-O) on taxable value", pct(c.tds_bps)]]} />
        </Panel>
        <div className="space-y-6">
          <Panel title="Approval policy" description="Who has to look before an action leaves the building." flush>
            <Rows rows={[
              ["Needs a human above", inr(c.approval_threshold_paise)],
              ["Always needs a human", c.always_approve.map((a) => a.replace(/_/g, " ")).join(", ")],
              ["Write-off tolerance", c.writeoff_tolerance_paise ? `${inr(c.writeoff_tolerance_paise)} (ledger note, no dispute)` : "none"],
            ]} />
          </Panel>
          <OutageSwitch />
          <Panel title="SKU to category map" description="Used to read store exports that have no category column." flush>
            <Rows rows={Object.entries(c.sku_categories).map(([k, v]) => [`${k}*`, v] as [string, string])} />
          </Panel>
        </div>
      </div>
    </>
  );
}
