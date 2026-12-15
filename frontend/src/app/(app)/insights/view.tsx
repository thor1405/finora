"use client";

import { useState, type FormEvent } from "react";
import { Award, Droplets, Lock, Plus, ShoppingBag, Sparkles, Trash2, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, EstimateNote, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Progress } from "@/components/finance/progress";
import { SimpleFormModal } from "@/components/finance/simple-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { useApi, useApiMutation, useBaseCurrency, omitId } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { parseMoneyInput } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

type Tab = "health" | "leaks" | "habits" | "afford" | "wishlist" | "progress";

export function InsightsView() {
  const [tab, setTab] = useState<Tab>("health");
  const currency = useBaseCurrency();
  return (
    <>
      <PageHeader title="Insights lab" description="Patterns and estimates computed from your own records. Nothing here is financial advice." />
      <Segmented label="Insight" value={tab} onChange={setTab} className="mb-4 flex-wrap" options={[{ value: "health", label: "Health score" }, { value: "leaks", label: "Money leaks" }, { value: "habits", label: "Habits & inflation" }, { value: "afford", label: "Can I afford it?" }, { value: "wishlist", label: "Wishlist" }, { value: "progress", label: "Timeline & badges" }]} />
      {tab === "health" && <Health />}
      {tab === "leaks" && <Leaks currency={currency} />}
      {tab === "habits" && <Habits />}
      {tab === "afford" && <Afford currency={currency} />}
      {tab === "wishlist" && <Wishlist currency={currency} />}
      {tab === "progress" && <ProgressTab />}
    </>
  );
}

export type HealthT = { status: string; score: number | null; band: string | null; components: { key: string; label: string; weight: number; score: number | null; detail: string; tip: string; available: boolean }[];
  coverage_pct: number; focus: { key: string; label: string; tip: string }[]; disclaimer: string; history: { month: string; score: number }[]; message?: string };
function Health() {
  const h = useApi<HealthT>("/health-score");
  if (!h.data) return <PageSkeleton />;
  const d = h.data;
  if (d.score === null) return <Card><EmptyState icon={Sparkles} title="Not enough data for a score yet" body={d.message ?? "Record a month of income and spending."} /></Card>;
  return (
    <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <Card className="p-6 text-center">
        <p className="text-[13px] text-muted">Financial health</p>
        <p className="mt-2 text-[56px] font-semibold leading-none tracking-[-0.04em]">{d.score}</p>
        <Badge tone={d.score >= 70 ? "positive" : d.score >= 45 ? "warning" : "negative"} className="mt-2">{d.band}</Badge>
        <p className="mt-3 text-[12px] text-subtle">Based on {d.coverage_pct}% of the factors. {d.disclaimer}</p>
        {d.history.length > 1 && <p className="mt-2 text-[12px] text-muted">History: {d.history.map((x) => `${x.month.slice(5)}: ${x.score}`).join(" · ")}</p>}
      </Card>
      <Card spotlight={false} className="pb-5">
        <CardHeader title="What makes up your score" />
        <ul className="mt-3 space-y-3 px-6">
          {d.components.map((c) => (
            <li key={c.key} className="text-[13.5px]">
              <div className="flex items-baseline gap-2"><span className="font-medium">{c.label}</span><span className="text-[12px] text-subtle">weight {c.weight}</span><span className="ml-auto tabular">{c.available && c.score !== null ? `${Math.round(c.score * 100)}/100` : "no data"}</span></div>
              {c.available && c.score !== null && <Progress value={c.score * 100} className="mt-1" label={c.label} status={c.score < 0.4 ? "over" : c.score < 0.7 ? "warning" : "ok"} />}
              <p className="mt-1 text-muted">{c.detail}</p>
            </li>
          ))}
        </ul>
        {d.focus.length > 0 && <div className="mx-6 mt-4 rounded-[var(--radius-md)] bg-accent-soft p-3 text-[13.5px]"><p className="font-medium">Focus next</p>{d.focus.map((f) => <p key={f.key}>· {f.tip}</p>)}</div>}
      </Card>
    </div>
  );
}

type LeaksT = { findings: { type: string; title: string; detail: string; monthly_minor: number; yearly_minor: number; count?: number }[]; period_days: number; monthly_leak_minor: number };
function Leaks({ currency }: { currency: string }) {
  const l = useApi<LeaksT>("/insights/leaks");
  if (!l.data) return <PageSkeleton />;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <StatTile label="Possible leaks per month" hint={`Looking at the last ${l.data.period_days} days`}><Money minor={l.data.monthly_leak_minor} currency={currency} /></StatTile>
        <StatTile label="Per year at this rate"><Money minor={l.data.monthly_leak_minor * 12} currency={currency} /></StatTile>
      </div>
      {l.data.findings.length === 0 ? <Card><EmptyState icon={Droplets} title="No leaks found" body="No frequent small spends, rising bills or unused subscriptions stood out." /></Card> : (
        <div className="grid gap-3 md:grid-cols-2">
          {l.data.findings.map((f, i) => (
            <Card key={i} className="p-4 text-[13.5px]"><div className="flex items-start gap-2"><Droplets className="mt-0.5 size-4 text-warning" /><div className="flex-1"><p className="font-medium">{f.title}</p><p className="mt-1 text-muted">{f.detail}</p></div></div>
              <p className="mt-2 text-right">≈ <Money minor={f.monthly_minor} currency={currency} /> / month · <Money minor={f.yearly_minor} currency={currency} /> / year</p></Card>
          ))}
        </div>
      )}
    </div>
  );
}

type Behaviour = { patterns: { key: string; title: string; detail: string; suggestion: string }[]; no_spend_days: number; period_days: number; note: string };
type Inflation = { personal_inflation_pct: number | null; items: { key: string; type: string; old_median_minor: number; new_median_minor: number; change_pct: number }[]; tracked: number; note: string };
function Habits() {
  const b = useApi<Behaviour>("/insights/behaviour");
  const inf = useApi<Inflation>("/insights/inflation");
  const currency = useBaseCurrency();
  if (!b.data || !inf.data) return <PageSkeleton />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card spotlight={false} className="pb-5">
        <CardHeader title="Spending habits" description={`${b.data.no_spend_days} no-spend days in the last ${b.data.period_days}.`} />
        <ul className="mt-3 space-y-3 px-6 text-[13.5px]">
          {b.data.patterns.length === 0 && <li className="text-muted">No clear patterns yet.</li>}
          {b.data.patterns.map((p) => <li key={p.key}><p className="font-medium">{p.title}</p><p className="text-muted">{p.detail}</p><p className="text-accent">{p.suggestion}</p></li>)}
        </ul>
        <p className="mt-4 px-6 text-[12px] text-subtle">{b.data.note}</p>
      </Card>
      <Card spotlight={false} className="pb-5">
        <CardHeader title="Your personal inflation" description="Last 6 months vs the 6 before, at the same merchants." />
        <p className="mt-3 px-6 text-[32px] font-semibold">{inf.data.personal_inflation_pct === null ? "—" : `${inf.data.personal_inflation_pct > 0 ? "+" : ""}${inf.data.personal_inflation_pct}%`}</p>
        {inf.data.personal_inflation_pct === null && <p className="px-6 text-[13px] text-muted">Needs repeat purchases at the same places across a year.</p>}
        <ul className="mt-2 space-y-1 px-6 text-[13px]">{inf.data.items.slice(0, 8).map((i) => <li key={i.type + i.key} className="flex gap-2"><span className="flex-1 truncate capitalize">{i.key}</span><Money minor={i.old_median_minor} currency={currency} className="text-subtle" /> → <Money minor={i.new_median_minor} currency={currency} /><span className={i.change_pct > 0 ? "text-negative" : "text-positive"}>{i.change_pct > 0 ? "+" : ""}{i.change_pct}%</span></li>)}</ul>
        <div className="mt-3 px-6"><EstimateNote>{inf.data.note}</EstimateNote></div>
      </Card>
    </div>
  );
}

type AffordT = { affordability_index: number; verdict: "comfortable" | "stretch" | "not_now"; reasons: string[]; liquid_after_minor: number; cost_per_use_minor?: number | null;
  opportunity_cost?: { years: number; annual_return_pct: number; future_value_minor: number; note: string }; suggestions?: string[] };
function Afford({ currency }: { currency: string }) {
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [monthly, setMonthly] = useState("");
  const [uses, setUses] = useState("");
  const [r, setR] = useState<AffordT | null>(null);
  const [busy, setBusy] = useState(false);
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  async function submit(e: FormEvent) {
    e.preventDefault();
    const p = parseMoneyInput(price, exp);
    if (!p) return toast.error("Enter a price.");
    const m = monthly ? parseMoneyInput(monthly, exp) ?? 0 : 0;
    setBusy(true);
    try { setR(await api<AffordT>("/simulate/purchase", { method: "POST", json: { name: name || "Purchase", price_minor: p, monthly_cost_minor: m, ...(uses ? { expected_uses: Number(uses) } : {}) } })); }
    catch (err) { toast.error(err instanceof ApiError ? err.message : "Failed"); } finally { setBusy(false); }
  }
  const tone = r?.verdict === "comfortable" ? "positive" : r?.verdict === "stretch" ? "warning" : "negative";
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card spotlight={false} className="p-5">
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Field label="What is it?" htmlFor="af-n" className="sm:col-span-2"><Input id="af-n" value={name} onChange={(e) => setName(e.target.value)} placeholder="New phone" /></Field>
          <Field label={`Price (${currency})`} htmlFor="af-p"><Input id="af-p" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} /></Field>
          <Field label="Ongoing cost / month" htmlFor="af-m"><Input id="af-m" inputMode="decimal" value={monthly} onChange={(e) => setMonthly(e.target.value)} placeholder="0" /></Field>
          <Field label="Times you'll use it (optional)" htmlFor="af-u"><Input id="af-u" type="number" min={1} value={uses} onChange={(e) => setUses(e.target.value)} /></Field>
          <div className="flex items-end"><Button type="submit" loading={busy} className="w-full"><ShoppingBag /> Evaluate</Button></div>
        </form>
      </Card>
      {r ? (
        <Card className="p-5 text-[14px]">
          <div className="flex items-center gap-3"><span className="text-[40px] font-semibold leading-none">{r.affordability_index}</span><div><p className="text-[12px] text-subtle">Affordability index / 100</p><Badge tone={tone}>{r.verdict.replace("_", " ")}</Badge></div></div>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-muted">{r.reasons.map((x) => <li key={x}>{x}</li>)}</ul>
          {r.cost_per_use_minor ? <p className="mt-3">Cost per use ≈ <Money minor={r.cost_per_use_minor} currency={currency} /></p> : null}
          {r.opportunity_cost && <p className="mt-1">Invested instead for {r.opportunity_cost.years} years at {r.opportunity_cost.annual_return_pct}%: ≈ <Money minor={r.opportunity_cost.future_value_minor} currency={currency} /> <span className="text-[12px] text-subtle">({r.opportunity_cost.note})</span></p>}
          {r.suggestions && <ul className="mt-3 space-y-1 text-accent">{r.suggestions.map((s) => <li key={s}>→ {s}</li>)}</ul>}
          <div className="mt-3"><EstimateNote>Uses your recent income, spending, emergency-fund target and goals.</EstimateNote></div>
        </Card>
      ) : <Card><EmptyState icon={TrendingUp} title="Thinking about buying something?" body="See how it fits your cash, emergency fund and goals before you decide." /></Card>}
    </div>
  );
}

type Wish = { id: string; name: string; price_minor: number; priority: number; status: "waiting" | "bought" | "dropped"; cooling_until: string; ready: boolean; url?: string | null; evaluation: { affordability_index: number; verdict: string; reasons: string[] } };
function Wishlist({ currency }: { currency: string }) {
  const list = useApi<Wish[]>("/wishlist");
  const [adding, setAdding] = useState(false);
  const create = useApiMutation<object>("POST", "/wishlist", { invalidate: ["/wishlist"], success: "Added to wishlist", onSuccess: () => setAdding(false) });
  const patch = useApiMutation<{ id: string; status: string }>("PATCH", (b) => `/wishlist/${b.id}`, { invalidate: ["/wishlist"], body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/wishlist/${id}`, { invalidate: ["/wishlist"] });
  if (!list.data) return <PageSkeleton />;
  return (
    <>
      <div className="mb-3 flex justify-end"><Button size="sm" onClick={() => setAdding(true)}><Plus /> Add wish</Button></div>
      {list.data.length === 0 ? <Card><EmptyState icon={Lock} title="Wishlist is empty" body="Park things you want here. A cooling-off period helps separate wants from impulses." /></Card> : (
        <div className="grid gap-3 md:grid-cols-2">
          {list.data.map((w) => (
            <Card key={w.id} className="p-4 text-[13.5px]">
              <div className="flex items-start gap-2"><div className="flex-1"><p className="font-medium">{w.name}</p><p className="text-subtle">{w.status === "waiting" ? (w.ready ? "Cooling-off finished" : `Cooling off until ${w.cooling_until}`) : w.status}</p></div><Money minor={w.price_minor} currency={currency} className="font-medium" /></div>
              <p className="mt-2"><Badge tone={w.evaluation.verdict === "comfortable" ? "positive" : w.evaluation.verdict === "stretch" ? "warning" : "negative"}>{w.evaluation.affordability_index}/100 · {w.evaluation.verdict.replace("_", " ")}</Badge></p>
              {w.status === "waiting" && <div className="mt-3 flex gap-1"><Button size="sm" variant="secondary" onClick={() => patch.mutate({ id: w.id, status: "bought" })}>Bought it</Button><Button size="sm" variant="ghost" onClick={() => patch.mutate({ id: w.id, status: "dropped" })}>Don&apos;t need it</Button>
                <Button size="icon" variant="ghost" className="ml-auto" aria-label={`Delete ${w.name}`} onClick={() => remove.mutate(w.id)}><Trash2 /></Button></div>}
            </Card>
          ))}
        </div>
      )}
      <SimpleFormModal open={adding} onOpenChange={setAdding} title="Add to wishlist" currency={currency} busy={create.isPending}
        fields={[{ name: "name", label: "Item", type: "text", required: true, maxLength: 60 }, { name: "price_minor", label: "Price", type: "money", required: true },
          { name: "cooling_days", label: "Cooling-off days", type: "number", min: 0, max: 365, initial: "30" }, { name: "priority", label: "Priority (1–5)", type: "number", min: 1, max: 5, initial: "3" },
          { name: "url", label: "Link (optional)", type: "url", placeholder: "https://…" }]}
        onSubmit={(v) => create.mutate(Object.fromEntries(Object.entries(v).filter(([, x]) => x !== null)))} />
    </>
  );
}

type Ach = { items: { key: string; title: string; description: string; points: number; unlocked: boolean; unlocked_at: string | null }[]; points: number; level: number; next_level_at: number | null; logging_streak_days: number };
function ProgressTab() {
  const a = useApi<Ach>("/achievements");
  const t = useApi<{ date: string; type: string; title: string }[]>("/insights/timeline");
  if (!a.data || !t.data) return <PageSkeleton />;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <Card spotlight={false} className="pb-5">
        <CardHeader title={`Level ${a.data.level} · ${a.data.points} points`} description={`${a.data.logging_streak_days}-day logging streak. Badges reward habits, not spending.`} />
        <ul className="mt-4 grid gap-2 px-6 sm:grid-cols-2">
          {a.data.items.map((x) => (
            <li key={x.key} className={`flex gap-3 rounded-[var(--radius-md)] border p-3 text-[13px] ${x.unlocked ? "border-accent/40 bg-accent-soft" : "border-border opacity-70"}`}>
              {x.unlocked ? <Award className="size-5 shrink-0 text-accent" /> : <Lock className="size-5 shrink-0 text-subtle" />}
              <div><p className="font-medium">{x.title} <span className="text-[11.5px] text-subtle">+{x.points}</span></p><p className="text-muted">{x.description}</p></div>
            </li>
          ))}
        </ul>
      </Card>
      <Card spotlight={false} className="pb-5">
        <CardHeader title="Your financial timeline" />
        <ol className="mt-3 space-y-3 border-l border-border pl-4 ml-6 mr-6 text-[13px]">
          {t.data.length === 0 && <li className="text-muted">Milestones appear here as you go.</li>}
          {t.data.map((e, i) => <li key={i} className="relative"><span className="absolute -left-[21px] top-1.5 size-2 rounded-full bg-accent" /><p className="text-subtle">{e.date}</p><p>{e.title}</p></li>)}
        </ol>
      </Card>
    </div>
  );
}
