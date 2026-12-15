"use client";

import { useState } from "react";
import { AlertTriangle, Plus, Repeat, Trash2 } from "lucide-react";
import { EmptyState, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { SimpleFormModal } from "@/components/finance/simple-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { useApi, useApiMutation, useBaseCurrency, omitId } from "@/hooks/use-api";
import { minorToDecimalString } from "@/lib/money";

type Sub = { id: string; name: string; amount_minor: number; cadence: string; status: "active" | "paused" | "marked_cancelled"; next_due: string | null; annual_cost_minor: number;
  price_history: { date: string; amount_minor: number }[]; usage: string | null; last_charged: string | null; charged_after_cancel: string | null; trial_ends: string | null; cancel_note: string };
type Subs = { subscriptions: Sub[]; monthly_total_minor: number; annual_total_minor: number; low_usage: string[] };
type Detected = { merchant_key: string; name: string; cadence: string; amount_minor: number; occurrences: number; last_charged: string; next_expected: string; price_change_minor: number;
  possibly_ended: boolean; confidence: number; tracked: boolean; annual_cost_minor: number; category_id: string | null; wallet_id: string | null };
const CADENCES = [["monthly", "Monthly"], ["weekly", "Weekly"], ["quarterly", "Quarterly"], ["yearly", "Yearly"]] as const;
const INV = ["/subscriptions", "/calendar", "/dashboard", "/forecast", "/recurring"];

export function SubscriptionsView() {
  const currency = useBaseCurrency();
  const data = useApi<Subs>("/subscriptions");
  const detected = useApi<Detected[]>("/subscriptions/detected");
  const [form, setForm] = useState<Partial<Detected> | null>(null);
  const create = useApiMutation<object>("POST", "/subscriptions", { invalidate: INV, success: "Subscription tracked", onSuccess: () => setForm(null) });
  const patch = useApiMutation<{ id: string; [k: string]: unknown }>("PATCH", (b) => `/subscriptions/${b.id}`, { invalidate: INV, body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/subscriptions/${id}`, { invalidate: INV, success: "Stopped tracking" });
  if (!data.data) return <PageSkeleton />;
  const d = data.data;
  const untracked = (detected.data ?? []).filter((x) => !x.tracked && !x.possibly_ended);

  return (
    <>
      <PageHeader title="Subscriptions" description="Track recurring charges, spot price rises and charges after you cancel." actions={<Button size="sm" onClick={() => setForm({})}><Plus /> Track subscription</Button>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <StatTile label="Per month"><Money minor={d.monthly_total_minor} currency={currency} /></StatTile>
        <StatTile label="Per year"><Money minor={d.annual_total_minor} currency={currency} /></StatTile>
        <StatTile label="Rarely used">{d.low_usage.length}</StatTile>
      </div>
      {d.subscriptions.length === 0 ? <Card><EmptyState icon={Repeat} title="Nothing tracked yet" body="FINORA looks for repeating charges in your transactions — confirm them below." /></Card> : (
        <Card spotlight={false} className="overflow-hidden">
          <ul className="divide-y divide-border">
            {d.subscriptions.map((s) => {
              const prev = s.price_history.length > 1 ? s.price_history[s.price_history.length - 2].amount_minor : null;
              return (
                <li key={s.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-center gap-2 font-medium">{s.name}
                      {s.status === "marked_cancelled" && <Badge>marked cancelled</Badge>}{s.status === "paused" && <Badge>paused</Badge>}
                      {prev !== null && prev !== s.amount_minor && <Badge tone={s.amount_minor > prev ? "warning" : "positive"}>{s.amount_minor > prev ? "price up" : "price down"}</Badge>}
                      {s.trial_ends && <Badge tone="violet">trial ends {s.trial_ends}</Badge>}
                    </p>
                    <p className="text-[12.5px] text-subtle">{s.cadence}{s.next_due && s.status === "active" ? ` · next ${s.next_due}` : ""}{s.last_charged ? ` · last charged ${s.last_charged}` : ""}</p>
                    {s.charged_after_cancel && <p className="mt-1 flex items-center gap-1 text-[12.5px] text-negative"><AlertTriangle className="size-3.5" /> Charged on {s.charged_after_cancel} after you marked it cancelled. Contact the provider.</p>}
                  </div>
                  <div className="text-right"><Money minor={s.amount_minor} currency={currency} className="font-medium" /><p className="text-[12px] text-subtle"><Money minor={s.annual_cost_minor} currency={currency} /> / yr</p></div>
                  <Select aria-label={`How often do you use ${s.name}?`} value={s.usage ?? ""} onChange={(e) => patch.mutate({ id: s.id, usage: e.target.value || null })} className="w-36">
                    <option value="">Usage…</option><option value="often">Use often</option><option value="sometimes">Sometimes</option><option value="rarely">Rarely</option><option value="never">Never</option>
                  </Select>
                  <Select aria-label={`Status of ${s.name}`} value={s.status} onChange={(e) => patch.mutate({ id: s.id, status: e.target.value })} className="w-40" title={s.cancel_note}>
                    <option value="active">Active</option><option value="paused">Paused</option><option value="marked_cancelled">I cancelled it</option>
                  </Select>
                  <Button size="icon" variant="ghost" aria-label={`Stop tracking ${s.name}`} onClick={() => remove.mutate(s.id)}><Trash2 /></Button>
                </li>
              );
            })}
          </ul>
          <p className="border-t border-border px-5 py-3 text-[12.5px] text-subtle">FINORA can&apos;t cancel subscriptions for you — cancel with the provider, then mark it here so FINORA can warn you about later charges.</p>
        </Card>
      )}
      {untracked.length > 0 && (
        <Card spotlight={false} className="mt-6 pb-4">
          <CardHeader title="Detected in your transactions" description="Repeating charges with a regular rhythm. Confidence reflects how regular they are." />
          <ul className="mt-3 divide-y divide-border px-6 text-[14px]">
            {untracked.map((x) => (
              <li key={x.merchant_key} className="flex flex-wrap items-center gap-3 py-2.5">
                <span className="flex-1">{x.name} <span className="text-[12.5px] text-subtle">· {x.cadence} · {x.occurrences}× · next ≈ {x.next_expected}</span></span>
                <Badge tone={x.confidence >= 0.8 ? "positive" : "neutral"}>{Math.round(x.confidence * 100)}%</Badge>
                <Money minor={x.amount_minor} currency={currency} />
                <Button size="sm" variant="ghost" onClick={() => setForm(x)}>Track</Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <SimpleFormModal key={form?.merchant_key ?? "new"} open={!!form} onOpenChange={(o) => !o && setForm(null)} title="Track a subscription" currency={currency} busy={create.isPending}
        fields={[{ name: "name", label: "Name", type: "text", required: true, initial: form?.name, maxLength: 60 }, { name: "amount_minor", label: "Amount", type: "money", required: true, initial: form?.amount_minor ? minorToDecimalString(form.amount_minor, currency) : undefined },
          { name: "cadence", label: "Billed", type: "select", options: CADENCES, initial: form?.cadence }, { name: "next_due", label: "Next charge", type: "date", initial: form?.next_expected },
          { name: "trial_ends", label: "Free trial ends (optional)", type: "date" }]}
        onSubmit={(v) => create.mutate({ ...v, next_due: v.next_due || undefined, trial_ends: v.trial_ends || undefined, merchant: form?.name, category_id: form?.category_id ?? undefined, wallet_id: form?.wallet_id ?? undefined })} />
    </>
  );
}
