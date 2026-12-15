"use client";

import { useState, type FormEvent } from "react";
import { Gauge, Lightbulb, Plus, Trash2 } from "lucide-react";
import { EmptyState, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Progress, STATUS_LABEL } from "@/components/finance/progress";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { useApi, useApiMutation, useCategories } from "@/hooks/use-api";
import { parseMoneyInput } from "@/lib/finance";
import { CURRENCY_EXPONENTS, minorToDecimalString } from "@/lib/money";

type Budget = { id: string; name: string; method: string; period: string; category_ids: string[]; group: string | null; limit_minor: number; rollover_minor: number; available_minor: number;
  spent_minor: number; remaining_minor: number; used_pct: number; projected_minor: number; status: string; daily_allowance_minor: number; rollover: boolean; period_end: string };
type Budgets = { currency: string; month: string; budgets: Budget[]; income_minor: number; assigned_minor: number; unassigned_minor: number; zero_based_balanced: boolean };
type Suggestion = { category_id: string; name: string; suggested_limit_minor: number; median_minor: number; basis: string };
const INV = ["/budgets", "/dashboard", "/analytics", "/health-score"];

export function BudgetsView() {
  const data = useApi<Budgets>("/budgets");
  const suggestions = useApi<Suggestion[]>("/budgets/suggestions");
  const [open, setOpen] = useState<Partial<Suggestion> | null>(null);
  const remove = useApiMutation<string>("DELETE", (id) => `/budgets/${id}`, { invalidate: INV, success: "Budget removed" });
  const fifty = useApiMutation<object>("POST", "/budgets/fifty-thirty-twenty", { invalidate: INV, success: "50/30/20 budgets created from your income" });
  if (!data.data) return <PageSkeleton />;
  const d = data.data;
  const existing = new Set(d.budgets.flatMap((b) => b.category_ids));
  const sugg = (suggestions.data ?? []).filter((s) => !existing.has(s.category_id)).slice(0, 6);

  return (
    <>
      <PageHeader title="Budgets" description={`${new Date(`${d.month}-01T00:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" })} · category, envelope, zero-based or 50/30/20.`}
        actions={<div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => fifty.mutate({})} loading={fifty.isPending}>Use 50/30/20</Button><Button size="sm" onClick={() => setOpen({})}><Plus /> New budget</Button></div>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <StatTile label="Income this month"><Money minor={d.income_minor} currency={d.currency} /></StatTile>
        <StatTile label="Assigned to budgets"><Money minor={d.assigned_minor} currency={d.currency} /></StatTile>
        <StatTile label="Not yet assigned" hint={d.zero_based_balanced ? "Every rupee has a job (zero-based)." : "Zero-based budgeting assigns all income."}><Money minor={d.unassigned_minor} currency={d.currency} tone={d.unassigned_minor < 0 ? "negative" : undefined} /></StatTile>
      </div>
      {d.budgets.length === 0 ? (
        <Card><EmptyState icon={Gauge} title="No budgets yet" body="Start from a suggestion below — they're based on your real spending — or create your own." /></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {d.budgets.map((b) => {
            const st = STATUS_LABEL[b.status] ?? STATUS_LABEL.ok;
            return (
              <Card key={b.id} className="p-5">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1"><p className="truncate font-semibold">{b.name}</p><p className="text-[12.5px] text-subtle">{b.method.replace(/_/g, " ")}{b.group ? ` · ${b.group}` : ""}{b.rollover ? " · rolls over" : ""}</p></div>
                  <Badge tone={st.tone}>{st.text}</Badge>
                  <Button size="icon" variant="ghost" aria-label={`Delete ${b.name}`} onClick={() => confirm(`Delete the ${b.name} budget?`) && remove.mutate(b.id)}><Trash2 /></Button>
                </div>
                <div className="mt-4 flex items-baseline justify-between text-[14px]"><span><Money minor={b.spent_minor} currency={d.currency} className="font-semibold" /> spent</span><span className="text-muted">of <Money minor={b.available_minor} currency={d.currency} /></span></div>
                <Progress className="mt-2" value={b.used_pct} status={b.status as never} label={`${b.name} used`} />
                <div className="mt-3 grid grid-cols-2 gap-2 text-[12.5px] text-muted">
                  <span>{b.remaining_minor >= 0 ? <>Left <Money minor={b.remaining_minor} currency={d.currency} /></> : <>Over by <Money minor={-b.remaining_minor} currency={d.currency} className="text-negative" /></>}</span>
                  <span className="text-right">{b.remaining_minor > 0 ? <>≈ <Money minor={b.daily_allowance_minor} currency={d.currency} /> / day</> : null}</span>
                  <span className="col-span-2">Projected month end (estimate): <Money minor={b.projected_minor} currency={d.currency} /></span>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      {sugg.length > 0 && (
        <Card spotlight={false} className="mt-6 pb-4">
          <CardHeader title="Suggested budgets" description="Median of your last 3 complete months, plus 5% headroom." />
          <ul className="mt-3 divide-y divide-border px-6">
            {sugg.map((s) => (
              <li key={s.category_id} className="flex items-center gap-3 py-2.5 text-[14px]">
                <Lightbulb className="size-4 text-warning" /><span className="flex-1">{s.name}</span>
                <Money minor={s.suggested_limit_minor} currency={d.currency} /><Button size="sm" variant="ghost" onClick={() => setOpen(s)}>Use</Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <BudgetForm seed={open} currency={d.currency} onClose={() => setOpen(null)} />
    </>
  );
}

function BudgetForm({ seed, currency, onClose }: { seed: Partial<Suggestion> | null; currency: string; onClose: () => void }) {
  return (
    <Modal open={!!seed} onOpenChange={(v) => !v && onClose()} title="New budget">
      {seed && <BudgetFormBody key={seed.category_id ?? "new"} seed={seed} currency={currency} onClose={onClose} />}
    </Modal>
  );
}

function BudgetFormBody({ seed, currency, onClose }: { seed: Partial<Suggestion>; currency: string; onClose: () => void }) {
  const { data: cats } = useCategories();
  const [name, setName] = useState(seed.name ?? "");
  const [method, setMethod] = useState("category");
  const [categoryIds, setCategoryIds] = useState<string[]>(seed.category_id ? [seed.category_id] : []);
  const [group, setGroup] = useState("needs");
  const [limit, setLimit] = useState(seed.suggested_limit_minor ? minorToDecimalString(seed.suggested_limit_minor, currency) : "");
  const [rollover, setRollover] = useState(false);
  const [alert, setAlert] = useState("80");
  const [err, setErr] = useState<string>();
  const create = useApiMutation<object>("POST", "/budgets", { invalidate: INV, success: "Budget created", onSuccess: onClose });
  function submit(e: FormEvent) {
    e.preventDefault();
    const minor = parseMoneyInput(limit, CURRENCY_EXPONENTS[currency] ?? 2);
    if (!name.trim() || !minor) return setErr("Name and limit are required.");
    if (method === "category" && !categoryIds.length) return setErr("Choose at least one category.");
    create.mutate({ name: name.trim(), method, limit_minor: minor, rollover, alert_pct: Number(alert), ...(method === "fifty_thirty_twenty" ? { group } : { category_ids: categoryIds }) });
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Name" htmlFor="b-name" error={err}><Input id="b-name" value={name} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Method" htmlFor="b-method"><Select id="b-method" value={method} onChange={(e) => setMethod(e.target.value)}><option value="category">Category</option><option value="envelope">Envelope</option><option value="zero_based">Zero-based</option><option value="fifty_thirty_twenty">50/30/20 group</option></Select></Field>
        <Field label={`Monthly limit (${currency})`} htmlFor="b-limit"><Input id="b-limit" inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>
      </div>
      {method === "fifty_thirty_twenty" ? (
        <Field label="Group" htmlFor="b-group"><Select id="b-group" value={group} onChange={(e) => setGroup(e.target.value)}><option value="needs">Needs</option><option value="wants">Wants</option><option value="savings">Savings</option></Select></Field>
      ) : (
        <Field label="Categories" htmlFor="b-cats" hint="Ctrl/Cmd-click to choose several.">
          <select id="b-cats" multiple value={categoryIds} onChange={(e) => setCategoryIds(Array.from(e.target.selectedOptions).map((o) => o.value))}
            className="h-36 w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 p-2 text-[14px]">
            {cats?.filter((c) => c.kind === "expense").map((c) => <option key={c.id} value={c.id}>{c.parent_id ? "— " : ""}{c.name}</option>)}
          </select>
        </Field>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Field label="Alert at (%)" htmlFor="b-alert"><Input id="b-alert" type="number" min={10} max={100} value={alert} onChange={(e) => setAlert(e.target.value)} /></Field>
        <label className="flex items-end gap-2 pb-3 text-[14px] text-muted"><input type="checkbox" checked={rollover} onChange={(e) => setRollover(e.target.checked)} className="size-4 accent-[var(--accent)]" /> Roll unused money over</label>
      </div>
      <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" loading={create.isPending}>Create</Button></div>
    </form>
  );
}
