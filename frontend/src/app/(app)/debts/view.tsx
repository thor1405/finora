"use client";

import { useState } from "react";
import { CreditCard, Plus, Trash2 } from "lucide-react";
import { EmptyState, StatTile } from "@/components/finance/empty-state";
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
import { Modal } from "@/components/ui/modal";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useBaseCurrency, useWallets, omitId } from "@/hooks/use-api";
import { parseMoneyInput } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

type Debt = { id: string; name: string; kind: string; lender: string | null; principal_minor: number; balance_minor: number; annual_rate_pct: number; min_payment_minor: number; due_day: number | null;
  payoff_month: string | null; months_left: number | null; remaining_interest_minor: number | null; never_paid_off: boolean };
type Strategy = { method: string; months: number | null; total_interest_minor: number | null; debt_free_month: string | null; order: { id: string; name: string; paid_off: string | null }[]; feasible: boolean; message: string | null };
type Debts = { debts: Debt[]; total_minor: number; monthly_minimum_minor: number; snowball: Strategy | null; avalanche: Strategy | null; currency: string; estimate_note: string };
const KINDS = [["personal_loan", "Personal loan"], ["home_loan", "Home loan"], ["car_loan", "Vehicle loan"], ["education_loan", "Education loan"], ["credit_card", "Credit card"], ["bnpl", "Buy now, pay later"], ["informal", "Informal (friends/family)"], ["other", "Other"]] as const;
const INV = ["/debts", "/dashboard", "/calendar", "/health-score", "/simulate", ...LEDGER_DEPENDENTS];

export function DebtsView() {
  const currency = useBaseCurrency();
  const data = useApi<Debts>("/debts");
  const { data: wallets } = useWallets();
  const [adding, setAdding] = useState(false);
  const [paying, setPaying] = useState<Debt | null>(null);
  const [planning, setPlanning] = useState<Debt | null>(null);
  const create = useApiMutation<object>("POST", "/debts", { invalidate: INV, success: "Debt added", onSuccess: () => setAdding(false) });
  const pay = useApiMutation<{ id: string; amount_minor: number; wallet_id?: string; date?: string }>("POST", (b) => `/debts/${b.id}/payments`, { invalidate: INV, success: "Payment recorded", onSuccess: () => setPaying(null), body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/debts/${id}`, { invalidate: INV, success: "Debt removed" });
  if (!data.data) return <PageSkeleton />;
  const d = data.data;

  return (
    <>
      <PageHeader title="Debts & EMIs" description={d.estimate_note} actions={<Button size="sm" onClick={() => setAdding(true)}><Plus /> Add debt</Button>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <StatTile label="Total owed"><Money minor={d.total_minor} currency={currency} /></StatTile>
        <StatTile label="Minimum payments / month"><Money minor={d.monthly_minimum_minor} currency={currency} /></StatTile>
        <StatTile label="Debt-free (estimate)" hint="Minimum payments; each cleared debt's payment rolls to the next">{d.avalanche?.debt_free_month ?? "—"}</StatTile>
      </div>
      {d.debts.length === 0 ? <Card><EmptyState icon={CreditCard} title="No debts tracked" body="Add loans, EMIs or credit-card balances to see payoff dates and interest." /></Card> : (
        <div className="grid gap-4 md:grid-cols-2">
          {d.debts.map((x) => (
            <Card key={x.id} className="p-5">
              <div className="flex items-start gap-2"><div className="flex-1"><p className="font-semibold">{x.name}</p><p className="text-[12.5px] text-subtle">{KINDS.find((k) => k[0] === x.kind)?.[1]}{x.lender ? ` · ${x.lender}` : ""} · {x.annual_rate_pct}% a year</p></div>
                {x.never_paid_off ? <Badge tone="negative">{x.min_payment_minor === 0 ? "No payment set" : "Payment too low"}</Badge> : <Badge>paid off {x.payoff_month}</Badge>}</div>
              <p className="mt-4 text-[22px] font-semibold"><Money minor={x.balance_minor} currency={currency} /></p>
              <Progress className="mt-2" value={x.principal_minor ? (1 - x.balance_minor / x.principal_minor) * 100 : 0} label={`${x.name} repaid`} />
              <p className="mt-2 text-[12.5px] text-muted">EMI <Money minor={x.min_payment_minor} currency={currency} />{x.due_day ? ` on day ${x.due_day}` : ""}{x.remaining_interest_minor !== null ? <> · ≈ <Money minor={x.remaining_interest_minor} currency={currency} /> interest left</> : null}</p>
              {x.never_paid_off && <p className="mt-1 text-[12.5px] text-negative">{x.min_payment_minor === 0 ? "No monthly payment is set, so there is no payoff date yet." : "At this payment the balance never reaches zero — the interest is at least as large as the payment."}</p>}
              <div className="mt-4 flex gap-1">
                <Button size="sm" variant="secondary" onClick={() => setPaying(x)}>Record payment</Button>
                <Button size="sm" variant="ghost" onClick={() => setPlanning(x)}>Prepayment planner</Button>
                <Button size="icon" variant="ghost" className="ml-auto" aria-label={`Remove ${x.name}`} onClick={() => confirm(`Remove ${x.name}?`) && remove.mutate(x.id)}><Trash2 /></Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      {d.debts.length > 1 && d.snowball && d.avalanche && (
        <Card spotlight={false} className="mt-6 pb-5">
          <CardHeader title="Snowball vs avalanche" description="Same total monthly payment; the order differs. Estimates." />
          <div className="mt-4 grid gap-4 px-6 sm:grid-cols-2">
            {[d.snowball, d.avalanche].map((s) => s && (
              <div key={s.method} className="rounded-[var(--radius-lg)] bg-bg-sunken p-4 text-[14px]">
                <p className="font-medium capitalize">{s.method} <span className="text-[12.5px] font-normal text-subtle">{s.method === "snowball" ? "smallest balance first" : "highest interest first"}</span></p>
                {s.feasible ? <><p className="mt-2">Debt-free {s.debt_free_month} · interest <Money minor={s.total_interest_minor ?? 0} currency={currency} /></p>
                  <ol className="mt-2 list-decimal pl-5 text-[13px] text-muted">{s.order.map((o) => <li key={o.id}>{o.name} — {o.paid_off}</li>)}</ol></> : <p className="mt-2 text-negative">{s.message}</p>}
              </div>
            ))}
          </div>
        </Card>
      )}
      <SimpleFormModal open={adding} onOpenChange={setAdding} title="Add debt" currency={currency} busy={create.isPending}
        fields={[{ name: "name", label: "Name", type: "text", required: true, maxLength: 60 }, { name: "kind", label: "Type", type: "select", options: KINDS },
          { name: "principal_minor", label: "Original amount", type: "money", required: true }, { name: "balance_minor", label: "Still owed (if different)", type: "money" },
          { name: "annual_rate_pct", label: "Interest rate (% a year)", type: "number", min: 0, max: 100, required: true }, { name: "min_payment_minor", label: "Monthly EMI / minimum", type: "money", required: true },
          { name: "due_day", label: "Due day of month", type: "number", min: 1, max: 31 }, { name: "lender", label: "Lender", type: "text", maxLength: 80 }]}
        onSubmit={(v) => create.mutate(Object.fromEntries(Object.entries(v).filter(([, x]) => x !== null)))} />
      <SimpleFormModal open={!!paying} onOpenChange={(o) => !o && setPaying(null)} title={`Payment for ${paying?.name ?? ""}`} description="Choosing a wallet also records the payment as an expense there." currency={currency} busy={pay.isPending}
        fields={[{ name: "amount_minor", label: "Amount", type: "money", required: true }, { name: "date", label: "Date", type: "date" },
          { name: "wallet_id", label: "Paid from", type: "select", options: [["", "Don't record as expense"], ...(wallets?.wallets.map((w) => [w.id, w.name] as const) ?? [])] }]}
        onSubmit={(v) => paying && pay.mutate({ id: paying.id, amount_minor: Number(v.amount_minor), ...(v.wallet_id ? { wallet_id: String(v.wallet_id) } : {}), ...(v.date ? { date: String(v.date) } : {}) })} />
      <Planner debt={planning} currency={currency} onClose={() => setPlanning(null)} />
    </>
  );
}

type Plan = { schedule: { rows: { month: string; payment_minor: number; interest_minor: number; principal_minor: number; balance_minor: number }[] };
  prepayment: { baseline: { months: number | null; total_interest_minor: number | null }; with_prepayment: { months: number | null; total_interest_minor: number | null }; interest_saved_minor: number | null; months_saved: number | null } };

function Planner({ debt, currency, onClose }: { debt: Debt | null; currency: string; onClose: () => void }) {
  const [extra, setExtra] = useState("");
  const [lump, setLump] = useState("");
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  const e = parseMoneyInput(extra || "0", exp) ?? 0;
  const l = parseMoneyInput(lump || "0", exp) ?? 0;
  const plan = useApi<Plan>(debt ? `/debts/${debt.id}/schedule?extra_monthly_minor=${e}&lump_sum_minor=${l}` : null);
  const p = plan.data?.prepayment;
  return (
    <Modal open={!!debt} onOpenChange={(o) => !o && onClose()} title={`Prepayment planner · ${debt?.name ?? ""}`} description="See what paying a little extra does. Estimates — your lender's numbers may differ." wide>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Extra each month" htmlFor="pp-extra"><Input id="pp-extra" inputMode="decimal" value={extra} onChange={(ev) => setExtra(ev.target.value)} placeholder="0" /></Field>
        <Field label="One-time lump sum now" htmlFor="pp-lump"><Input id="pp-lump" inputMode="decimal" value={lump} onChange={(ev) => setLump(ev.target.value)} placeholder="0" /></Field>
      </div>
      {p && (
        <div className="mt-4 grid gap-3 sm:grid-cols-2 text-[14px]">
          <div className="rounded-[var(--radius-md)] bg-bg-sunken p-3"><p className="text-muted">As is</p><p>{p.baseline.months ?? "∞"} months · interest {p.baseline.total_interest_minor !== null ? <Money minor={p.baseline.total_interest_minor} currency={currency} /> : "—"}</p></div>
          <div className="rounded-[var(--radius-md)] bg-bg-sunken p-3"><p className="text-muted">With prepayment</p><p>{p.with_prepayment.months ?? "∞"} months · interest {p.with_prepayment.total_interest_minor !== null ? <Money minor={p.with_prepayment.total_interest_minor} currency={currency} /> : "—"}</p></div>
          {p.interest_saved_minor !== null && p.interest_saved_minor > 0 && <p className="sm:col-span-2 font-medium text-positive">Saves ≈ <Money minor={p.interest_saved_minor} currency={currency} /> and {p.months_saved} months.</p>}
        </div>
      )}
      {plan.data && (
        <div className="mt-4 max-h-64 overflow-auto rounded-[var(--radius-md)] border border-border">
          <table className="w-full text-[12.5px]"><thead className="sticky top-0 bg-bg-elevated text-muted"><tr><th className="px-2 py-1.5 text-left">Month</th><th className="px-2 text-right">Payment</th><th className="px-2 text-right">Interest</th><th className="px-2 text-right">Balance</th></tr></thead>
            <tbody>{plan.data.schedule.rows.slice(0, 120).map((r) => <tr key={r.month} className="border-t border-border"><td className="px-2 py-1">{r.month}</td><td className="px-2 text-right tabular"><Money minor={r.payment_minor} currency={currency} /></td><td className="px-2 text-right tabular"><Money minor={r.interest_minor} currency={currency} /></td><td className="px-2 text-right tabular"><Money minor={r.balance_minor} currency={currency} /></td></tr>)}</tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}
