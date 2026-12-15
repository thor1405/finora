"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight, Play, Plus, Trash2 } from "lucide-react";
import { Money } from "@/components/finance/money";
import { SimpleFormModal } from "@/components/finance/simple-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useBaseCurrency, useCategories, useWallets, omitId } from "@/hooks/use-api";
import { monthIso, todayIso } from "@/lib/finance";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

type Cal = { month: string; days: Record<string, { income_minor: number; expense_minor: number; count: number }>; events: { date: string; type: string; title: string; amount_minor: number; kind: string }[]; unconverted_count: number };
type Rec = { id: string; name: string; kind: string; amount_minor: number; cadence: string; interval: number; next_date: string; auto_create: boolean; active: boolean; wallet_id: string };
type Recurring = { items: Rec[]; upcoming: { date: string; id: string; title: string; amount_minor: number; kind: string; auto_create: boolean }[] };
const INV = ["/recurring", "/calendar", "/forecast", "/dashboard"];

function shift(month: string, delta: number) {
  const [y, m] = month.split("-").map(Number);
  return monthIso(new Date(y, m - 1 + delta, 1));
}

export function CalendarView() {
  const currency = useBaseCurrency();
  const [month, setMonth] = useState(monthIso());
  const [selected, setSelected] = useState<string | null>(null);
  const cal = useApi<Cal>(`/calendar?month=${month}`);
  const rec = useApi<Recurring>("/recurring");
  const { data: wallets } = useWallets();
  const { data: cats } = useCategories();
  const [adding, setAdding] = useState(false);
  const create = useApiMutation<object>("POST", "/recurring", { invalidate: INV, success: "Recurring item added", onSuccess: () => setAdding(false) });
  const patch = useApiMutation<{ id: string; active?: boolean; auto_create?: boolean }>("PATCH", (b) => `/recurring/${b.id}`, { invalidate: INV, body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/recurring/${id}`, { invalidate: INV, success: "Removed" });
  const run = useApiMutation<undefined, { created: string[] }>("POST", "/recurring/run", { invalidate: [...INV, ...LEDGER_DEPENDENTS], success: (r) => `${r.created.length} due item${r.created.length === 1 ? "" : "s"} recorded` });

  if (!cal.data) return <PageSkeleton />;
  const [y, m] = month.split("-").map(Number);
  const first = new Date(y, m - 1, 1);
  const days = new Date(y, m, 0).getDate();
  const pad = (first.getDay() + 6) % 7;
  const today = todayIso();
  const eventsBy = new Map<string, Cal["events"]>();
  for (const e of cal.data.events) eventsBy.set(e.date, [...(eventsBy.get(e.date) ?? []), e]);
  const sel = selected ? { totals: cal.data.days[selected], events: eventsBy.get(selected) ?? [] } : null;

  return (
    <>
      <PageHeader title="Calendar" description="Past spending and income, plus upcoming bills, EMIs, subscriptions and recurring items."
        actions={<div className="flex items-center gap-1"><Button size="icon" variant="ghost" aria-label="Previous month" onClick={() => setMonth(shift(month, -1))}><ChevronLeft /></Button>
          <span className="w-36 text-center text-[14px] font-medium">{first.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</span>
          <Button size="icon" variant="ghost" aria-label="Next month" onClick={() => setMonth(shift(month, 1))}><ChevronRight /></Button></div>} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <Card spotlight={false} className="p-3">
          <div className="grid grid-cols-7 gap-1 text-center text-[11.5px] text-subtle">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d} className="py-1">{d}</span>)}</div>
          <div className="grid grid-cols-7 gap-1">
            {Array.from({ length: pad }).map((_, i) => <span key={`p${i}`} />)}
            {Array.from({ length: days }, (_, i) => {
              const iso = `${month}-${String(i + 1).padStart(2, "0")}`;
              const t = cal.data.days[iso];
              const ev = eventsBy.get(iso) ?? [];
              return (
                <button key={iso} type="button" onClick={() => setSelected(iso)} aria-pressed={selected === iso}
                  className={cn("min-h-[74px] rounded-[var(--radius-md)] border p-1.5 text-left text-[11.5px] transition-colors hover:border-accent", selected === iso ? "border-accent bg-accent-soft" : "border-border", iso === today && "ring-1 ring-accent")}>
                  <span className={cn("font-medium", iso === today ? "text-accent" : "text-muted")}>{i + 1}</span>
                  {t?.expense_minor ? <span className="block truncate tabular text-fg">−{formatMoney(t.expense_minor, currency, { compact: true })}</span> : null}
                  {t?.income_minor ? <span className="block truncate tabular text-positive">+{formatMoney(t.income_minor, currency, { compact: true })}</span> : null}
                  {ev.length > 0 && <span className="mt-0.5 block truncate text-violet">● {ev.length} due</span>}
                </button>
              );
            })}
          </div>
        </Card>
        <div className="space-y-4">
          <Card spotlight={false} className="p-5">
            <p className="text-[14px] font-semibold">{selected ? new Date(`${selected}T00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }) : "Pick a day"}</p>
            {sel && (
              <div className="mt-3 space-y-2 text-[13.5px]">
                {sel.totals ? <p>{sel.totals.count} transactions · spent <Money minor={sel.totals.expense_minor} currency={currency} />{sel.totals.income_minor ? <> · earned <Money minor={sel.totals.income_minor} currency={currency} /></> : null}</p> : <p className="text-muted">No transactions.</p>}
                {sel.events.map((e, i) => <p key={i} className="flex gap-2"><Badge tone="violet">{e.type}</Badge>{e.title}<span className="ml-auto"><Money minor={e.amount_minor} currency={currency} /></span></p>)}
              </div>
            )}
          </Card>
          <Card spotlight={false} className="pb-4">
            <CardHeader title="Recurring" action={<div className="flex"><Button size="icon" variant="ghost" aria-label="Record due items now" title="Record due items now" onClick={() => run.mutate(undefined)}><Play /></Button><Button size="icon" variant="ghost" aria-label="Add recurring item" onClick={() => setAdding(true)}><Plus /></Button></div>} />
            <ul className="mt-2 space-y-2 px-6 text-[13px]">
              {rec.data?.items.length === 0 && <li className="text-muted">Rent, salary, SIPs… add anything that repeats.</li>}
              {rec.data?.items.map((r) => (
                <li key={r.id} className="rounded-[var(--radius-md)] bg-bg-sunken p-2.5">
                  <div className="flex items-center gap-2"><span className="flex-1 truncate font-medium">{r.name}</span><Money minor={r.kind === "income" ? r.amount_minor : -r.amount_minor} currency={currency} tone="auto" /></div>
                  <div className="mt-1 flex items-center gap-2 text-subtle"><span>{r.cadence} · next {r.next_date}</span>
                    <span className="ml-auto flex items-center gap-1">auto <Switch checked={r.auto_create} onCheckedChange={(v) => patch.mutate({ id: r.id, auto_create: v })} label={`Record ${r.name} automatically`} /></span>
                    <button type="button" aria-label={`Delete ${r.name}`} className="hover:text-negative" onClick={() => remove.mutate(r.id)}><Trash2 className="size-3.5" /></button></div>
                </li>
              ))}
            </ul>
            <p className="mt-3 px-6 text-[11.5px] text-subtle">Auto items are recorded on their date. Others only remind you.</p>
          </Card>
        </div>
      </div>
      <SimpleFormModal open={adding} onOpenChange={setAdding} title="Add recurring item" currency={currency} busy={create.isPending}
        fields={[{ name: "name", label: "Name", type: "text", required: true, maxLength: 60 }, { name: "kind", label: "Type", type: "select", options: [["expense", "Expense"], ["income", "Income"]] },
          { name: "amount_minor", label: "Amount", type: "money", required: true }, { name: "wallet_id", label: "Wallet", type: "select", options: wallets?.wallets.map((w) => [w.id, w.name] as const) ?? [] },
          { name: "category_id", label: "Category", type: "select", options: [["", "Auto"], ...(cats?.map((c) => [c.id, `${c.name} (${c.kind})`] as const) ?? [])] },
          { name: "cadence", label: "Repeats", type: "select", options: [["monthly", "Monthly"], ["weekly", "Weekly"], ["daily", "Daily"], ["quarterly", "Quarterly"], ["yearly", "Yearly"]] },
          { name: "next_date", label: "Next date", type: "date", required: true, initial: todayIso() }, { name: "auto_create", label: "Record automatically", type: "checkbox" }]}
        onSubmit={(v) => create.mutate({ ...v, category_id: v.category_id || undefined })} />
    </>
  );
}
