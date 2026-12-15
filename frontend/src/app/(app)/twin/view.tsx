"use client";

import { useState } from "react";
import { Brain, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { ChartCard } from "@/components/charts/charts";
import type { Spec } from "@/components/charts/spec";
import { EmptyState, EstimateNote, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Progress } from "@/components/finance/progress";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { useApi, useBaseCurrency } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { parseMoneyInput } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

type Tab = "future" | "whatif" | "stress" | "freedom" | "past";
type Twin = { currency: string; months_of_history: number; monthly_income_minor: number; monthly_spend_minor: number; liquid_minor: number; net_worth_minor: number; ready: boolean; converted: boolean };
type Point = { month: string; value: number; low: number; high: number };
type Fit = { status: string; model?: string; backtest_mae_minor?: number; backtest_mape_pct?: number; points?: Point[]; message?: string };
type Forecast = { currency: string; history: { month: string; expense: number; income: number }[]; expense: Fit; income: Fit; interval: string };
type Cash = { starting_balance_minor: number; series: { date: string; balance: number; scheduled: number }[]; shortage_date: string | null; lowest_balance_minor: number; lowest_on: string; basis: string };

export function TwinView() {
  const [tab, setTab] = useState<Tab>("future");
  const twin = useApi<Twin>("/simulate/twin");
  const currency = useBaseCurrency();
  if (!twin.data) return <PageSkeleton />;
  const t = twin.data;
  return (
    <>
      <PageHeader title="Digital twin" description="A model of your finances built from your own history. Everything here is an estimate, labelled as such." />
      {!t.ready ? <Card><EmptyState icon={Brain} title="Your twin needs more history" body="Record at least a couple of months of income and spending to run simulations." /></Card> : (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-4">
            <StatTile label="Typical monthly income" hint={`From ${t.months_of_history} months`}><Money minor={t.monthly_income_minor} currency={currency} /></StatTile>
            <StatTile label="Typical monthly spending"><Money minor={t.monthly_spend_minor} currency={currency} /></StatTile>
            <StatTile label="Liquid money"><Money minor={t.liquid_minor} currency={currency} estimated={t.converted} /></StatTile>
            <StatTile label="Net worth"><Money minor={t.net_worth_minor} currency={currency} estimated={t.converted} /></StatTile>
          </div>
          <Segmented label="Simulation" value={tab} onChange={setTab} className="mb-4 flex-wrap" options={[{ value: "future", label: "Forecast" }, { value: "whatif", label: "What if…" }, { value: "stress", label: "Stress test" }, { value: "freedom", label: "Freedom countdown" }, { value: "past", label: "Time machine" }]} />
          {tab === "future" && <Future currency={currency} />}
          {tab === "whatif" && <WhatIf currency={currency} />}
          {tab === "stress" && <Stress currency={currency} />}
          {tab === "freedom" && <Freedom currency={currency} />}
          {tab === "past" && <TimeMachine currency={currency} />}
        </>
      )}
    </>
  );
}

function Future({ currency }: { currency: string }) {
  const f = useApi<Forecast>("/forecast?horizon=6");
  const cash = useApi<Cash>("/forecast/cash");
  if (!f.data || !cash.data) return <PageSkeleton />;
  const rows = [
    ...f.data.history.map((h) => ({ month: h.month, actual: h.expense, forecast: null as number | null, low: null as number | null, high: null as number | null })),
    ...(f.data.expense.points ?? []).map((p) => ({ month: p.month, actual: null, forecast: p.value, low: p.low, high: p.high })),
  ];
  const spendSpec: Spec = rows.length ? { form: "cartesian", variant: "line", x: "month", xLabel: "Month", unit: "money", rows, series: [{ key: "actual", label: "Actual" }, { key: "forecast", label: "Forecast" }, { key: "low", label: `Low (${f.data.interval})` }, { key: "high", label: `High (${f.data.interval})` }] } : { form: "empty" };
  const cashSpec: Spec = { form: "cartesian", variant: "area", x: "date", xLabel: "Date", unit: "money", rows: cash.data.series, series: [{ key: "balance", label: "Projected balance" }] };
  const fit = f.data.expense;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-2">
        <ChartCard chart={{ id: "fc", title: "Monthly spending forecast", type: "line", description: fit.status === "ok" ? `Model: ${fit.model}, picked by back-testing (average error ${fit.backtest_mape_pct}%).` : fit.message ?? "Needs at least 4 months of history.", data: null }} spec={fit.status === "ok" ? spendSpec : { form: "empty" }} currency={currency} />
        <EstimateNote>The Low and High lines mark the range where 80% of back-tested months fell. It is not a guarantee.</EstimateNote>
      </div>
      <div className="space-y-2">
        <ChartCard chart={{ id: "cash", title: "Cash for the next 60 days", type: "area", description: cash.data.basis, data: null }} spec={cashSpec} currency={currency} />
        <p className="text-[13px]">{cash.data.shortage_date ? <span className="text-negative">Projected to run short around {cash.data.shortage_date}.</span> : <>Lowest point ≈ <Money minor={cash.data.lowest_balance_minor} currency={currency} /> on {cash.data.lowest_on}.</>}</p>
      </div>
    </div>
  );
}

type Change = { type: string; pct?: number; amount_minor?: number; months?: number; start_month?: number; month?: number };
type WhatIfResult = { baseline: { series: { month: number; balance_minor: number }[]; end_balance_minor: number; runs_out_in_month: number | null }; scenario: { series: { month: number; balance_minor: number }[]; end_balance_minor: number; runs_out_in_month: number | null }; difference_minor: number; assumptions: string[] };
const CHANGE_TYPES = [["income_change", "Income changes by %"], ["income_pause", "Income stops for N months"], ["expense_change", "Spending changes by %"], ["new_recurring", "New monthly cost"], ["one_time", "One-time cost or windfall"]] as const;

function WhatIf({ currency }: { currency: string }) {
  const [changes, setChanges] = useState<Change[]>([{ type: "income_change", pct: 10 }]);
  const [months, setMonths] = useState(24);
  const [ret, setRet] = useState(0);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState({ type: "expense_change", value: "", months: "" });
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;

  function add() {
    const t = draft.type;
    const c: Change = { type: t };
    if (t.endsWith("_change")) { const n = Number(draft.value); if (!Number.isFinite(n) || !draft.value) return toast.error("Enter a percentage."); c.pct = n; }
    else if (t === "income_pause") { const n = Number(draft.months || draft.value); if (!n) return toast.error("Enter months."); c.months = n; }
    else { const neg = draft.value.trim().startsWith("-"); const v = parseMoneyInput(draft.value.replace("-", ""), exp); if (!v) return toast.error("Enter an amount."); c.amount_minor = t === "one_time" && neg ? -v : v; if (t === "one_time") c.month = 1; }
    setChanges([...changes, c]);
    setDraft({ ...draft, value: "", months: "" });
  }
  async function run() {
    setBusy(true);
    try { setResult(await api<WhatIfResult>("/simulate/what-if", { method: "POST", json: { changes, months, annual_return_pct: ret } })); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Simulation failed"); } finally { setBusy(false); }
  }
  const describe = (c: Change) => c.type === "income_pause" ? `Income stops for ${c.months} months` : c.pct !== undefined ? `${c.type === "income_change" ? "Income" : "Spending"} ${c.pct > 0 ? "+" : ""}${c.pct}%` : c.type === "new_recurring" ? `New monthly cost` : c.amount_minor && c.amount_minor < 0 ? "Windfall" : "One-time cost";
  const spec: Spec | null = result ? { form: "cartesian", variant: "line", x: "month", xLabel: "Month", unit: "money", series: [{ key: "baseline", label: "As things are" }, { key: "scenario", label: "With your changes" }],
    rows: result.baseline.series.map((b, i) => ({ month: `M${b.month}`, baseline: b.balance_minor, scenario: result.scenario.series[i]?.balance_minor ?? null })) } : null;

  return (
    <div className="grid gap-4 lg:grid-cols-[360px_minmax(0,1fr)]">
      <Card spotlight={false} className="space-y-4 p-5">
        <ul className="space-y-2 text-[13.5px]">
          {changes.map((c, i) => <li key={i} className="flex items-center gap-2 rounded-[var(--radius-md)] bg-bg-sunken px-3 py-2">{describe(c)}{c.amount_minor ? <Money minor={Math.abs(c.amount_minor)} currency={currency} className="text-muted" /> : null}<button type="button" aria-label="Remove change" className="ml-auto text-subtle hover:text-negative" onClick={() => setChanges(changes.filter((_, k) => k !== i))}><Trash2 className="size-3.5" /></button></li>)}
        </ul>
        <div className="space-y-2">
          <Select aria-label="Change type" value={draft.type} onChange={(e) => setDraft({ ...draft, type: e.target.value })}>{CHANGE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
          <div className="flex gap-2"><Input aria-label="Value" value={draft.value} onChange={(e) => setDraft({ ...draft, value: e.target.value })} placeholder={draft.type.endsWith("_change") ? "% e.g. -15" : draft.type === "income_pause" ? "months" : draft.type === "one_time" ? "amount (−x = windfall)" : "amount"} />
            <Button variant="secondary" onClick={add} aria-label="Add change"><Plus /></Button></div>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Months" htmlFor="wi-m"><Input id="wi-m" type="number" min={1} max={360} value={months} onChange={(e) => setMonths(Number(e.target.value) || 12)} /></Field>
          <Field label="Return % / yr" htmlFor="wi-r"><Input id="wi-r" type="number" min={-20} max={30} value={ret} onChange={(e) => setRet(Number(e.target.value) || 0)} /></Field>
        </div>
        <Button className="w-full" onClick={run} loading={busy}>Simulate</Button>
      </Card>
      <div className="space-y-3">
        {result && spec ? (
          <>
            <ChartCard chart={{ id: "wi", title: "Liquid money over time", type: "line", description: "Your twin with and without the changes.", data: null }} spec={spec} currency={currency} />
            <p className="text-[14px]">After {months} months: <Money minor={result.scenario.end_balance_minor} currency={currency} className="font-semibold" /> ({result.difference_minor >= 0 ? "+" : ""}<Money minor={result.difference_minor} currency={currency} tone="auto" /> vs today&apos;s path).
              {result.scenario.runs_out_in_month ? <span className="text-negative"> Money runs out in month {result.scenario.runs_out_in_month}.</span> : null}</p>
            <ul className="list-disc pl-5 text-[12.5px] text-subtle">{result.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
          </>
        ) : <Card><EmptyState icon={Brain} title="Build a scenario" body="Add changes on the left, then simulate. Nothing is changed in your real data." /></Card>}
      </div>
    </div>
  );
}

type Stress = { runway_months_without_income: number | null; resilience_pct: number; scenarios: { id: string; label: string; survives_12_months: boolean; runs_out_in_month: number | null; lowest_balance_minor: number; series: { month: number; balance_minor: number }[] }[]; assumptions: string[] };
function Stress({ currency }: { currency: string }) {
  const s = useApi<Stress>("/simulate/stress");
  if (!s.data) return <PageSkeleton />;
  const rows = s.data.scenarios[0]?.series.map((p, i) => ({ month: `M${p.month}`, ...Object.fromEntries(s.data!.scenarios.map((sc) => [sc.id, sc.series[i]?.balance_minor ?? null])) })) ?? [];
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <StatTile label="Resilience" hint="Share of scenarios you'd get through for 12 months">{s.data.resilience_pct}%</StatTile>
        <StatTile label="Runway with no income">{s.data.runway_months_without_income ?? "—"} months</StatTile>
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        {s.data.scenarios.map((sc) => (
          <Card key={sc.id} className="p-4 text-[13.5px]">
            <div className="flex items-center gap-2"><p className="flex-1 font-medium">{sc.label}</p><Badge tone={sc.survives_12_months ? "positive" : "negative"}>{sc.survives_12_months ? "Gets through" : `Short in month ${sc.runs_out_in_month}`}</Badge></div>
            <p className="mt-2 text-muted">Lowest balance <Money minor={sc.lowest_balance_minor} currency={currency} tone={sc.lowest_balance_minor < 0 ? "negative" : undefined} /></p>
          </Card>
        ))}
      </div>
      <ChartCard chart={{ id: "stress", title: "Liquid money under each scenario", type: "line", description: "12 months ahead.", data: null }} currency={currency}
        spec={{ form: "cartesian", variant: "line", x: "month", xLabel: "Month", unit: "money", rows, series: s.data.scenarios.map((sc) => ({ key: sc.id, label: sc.label })) }} />
      <ul className="list-disc pl-5 text-[12.5px] text-subtle">{s.data.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}

type Freedom = { fi_target_minor: number | null; fi_multiple: number; current_minor: number; monthly_saving_minor: number; annual_return_pct: number; months_to_fi: number | null; fi_month: string | null; progress_pct: number | null;
  emergency_fund: { target_minor: number; months_to_ready: number | null }; debt_free_month: string | null; assumptions: string[] };
function Freedom({ currency }: { currency: string }) {
  const [ret, setRet] = useState(6);
  const f = useApi<Freedom>(`/simulate/freedom?annual_return_pct=${ret}`);
  if (!f.data) return <PageSkeleton />;
  const d = f.data;
  const years = d.months_to_fi !== null ? Math.floor(d.months_to_fi / 12) : null;
  return (
    <div className="space-y-4">
      <Card className="p-6 text-center">
        <p className="text-[13px] text-muted">Financial independence (estimate)</p>
        <p className="mt-2 text-[40px] font-semibold tracking-[-0.03em]">{d.fi_month ? `${years}y ${d.months_to_fi! % 12}m` : "Not on current path"}</p>
        <p className="text-[14px] text-muted">{d.fi_month ? `around ${d.fi_month}` : "Saving more each month would start the countdown."}</p>
        {d.progress_pct !== null && <Progress value={d.progress_pct} className="mx-auto mt-4 max-w-md" label="Progress to independence" />}
        <p className="mt-2 text-[13px] text-subtle"><Money minor={d.current_minor} currency={currency} /> of {d.fi_target_minor ? <Money minor={d.fi_target_minor} currency={currency} /> : "—"} ({d.fi_multiple}× yearly spending)</p>
      </Card>
      <div className="grid gap-4 sm:grid-cols-3">
        <StatTile label="Saving per month"><Money minor={d.monthly_saving_minor} currency={currency} /></StatTile>
        <StatTile label="Emergency fund ready">{d.emergency_fund.months_to_ready === 0 ? "Already" : d.emergency_fund.months_to_ready !== null ? `in ${d.emergency_fund.months_to_ready} months` : "—"}</StatTile>
        <StatTile label="Debt-free">{d.debt_free_month ?? "No debts"}</StatTile>
      </div>
      <div className="flex items-center gap-2 text-[13px]"><label htmlFor="fr-ret" className="text-muted">Assumed return</label><Input id="fr-ret" type="number" min={0} max={15} value={ret} onChange={(e) => setRet(Number(e.target.value) || 0)} className="w-24" />% / year · multiple can be changed in Settings</div>
      <ul className="list-disc pl-5 text-[12.5px] text-subtle">{d.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}

type TM = { date: string; net_worth_then_minor: number; net_worth_now_minor: number; change_minor: number; month_then: { month: string; income_minor: number; spend_minor: number; top_categories: { name: string; value: number }[] }; month_now: { month: string; income_minor: number; spend_minor: number }; estimated: boolean };
function TimeMachine({ currency }: { currency: string }) {
  const [on, setOn] = useState(() => { const d = new Date(); d.setMonth(d.getMonth() - 3); return d.toISOString().slice(0, 10); });
  const tm = useApi<TM>(`/insights/time-machine?on=${on}`);
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-[14px]"><label htmlFor="tm-on">Travel back to</label><Input id="tm-on" type="date" value={on} max={new Date().toISOString().slice(0, 10)} onChange={(e) => e.target.value && setOn(e.target.value)} className="w-44" /></div>
      {tm.data && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="p-5"><CardHeader title={`Then · ${tm.data.date}`} />
            <div className="mt-3 space-y-1 px-6 text-[14px]"><p>Net worth <Money minor={tm.data.net_worth_then_minor} currency={currency} estimated={tm.data.estimated} className="font-semibold" /></p>
              <p className="text-muted">That month: earned <Money minor={tm.data.month_then.income_minor} currency={currency} />, spent <Money minor={tm.data.month_then.spend_minor} currency={currency} /></p>
              <ul className="mt-2 text-[13px] text-muted">{tm.data.month_then.top_categories.map((c) => <li key={c.name} className="flex"><span>{c.name}</span><span className="ml-auto"><Money minor={c.value} currency={currency} /></span></li>)}</ul></div>
          </Card>
          <Card className="p-5"><CardHeader title="Now" />
            <div className="mt-3 space-y-1 px-6 text-[14px]"><p>Net worth <Money minor={tm.data.net_worth_now_minor} currency={currency} className="font-semibold" /></p>
              <p>Change <Money minor={tm.data.change_minor} currency={currency} tone="auto" sign /></p>
              <p className="text-muted">This month so far: earned <Money minor={tm.data.month_now.income_minor} currency={currency} />, spent <Money minor={tm.data.month_now.spend_minor} currency={currency} /></p></div>
          </Card>
        </div>
      )}
    </div>
  );
}
