"use client";

import { useState, type FormEvent } from "react";
import { ArrowRightLeft, Archive, Plus, RefreshCw, Scale, Wallet as WalletIcon } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { EmptyState, EstimateNote, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useBaseCurrency, useWallets } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { CURRENCIES, parseSignedMoney, todayIso, WALLET_KINDS, type Wallet } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

type Rate = { id?: string; base: string; quote: string; rate: string; date: string; source: string };

export function WalletsView() {
  const { data, error } = useWallets();
  const base = useBaseCurrency();
  const [adding, setAdding] = useState(false);
  const [reconciling, setReconciling] = useState<Wallet | null>(null);
  const archive = useApiMutation<string>("DELETE", (id) => `/wallets/${id}`, { invalidate: LEDGER_DEPENDENTS, success: "Wallet archived" });
  if (error) return <p className="text-negative">{error.message}</p>;
  if (!data) return <PageSkeleton />;
  const label = Object.fromEntries(WALLET_KINDS);

  return (
    <>
      <PageHeader title="Wallets" description="Cash, bank, UPI, cards, loans and foreign currency — each with its own ledger."
        actions={<Button size="sm" onClick={() => setAdding(true)}><Plus /> Add wallet</Button>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <StatTile label="Net balance" hint={data.estimated ? <EstimateNote>Includes converted currencies.</EstimateNote> : undefined}><Money minor={data.total_minor} currency={data.base_currency} estimated={data.estimated} /></StatTile>
        <StatTile label="Assets"><Money minor={data.assets_minor} currency={data.base_currency} /></StatTile>
        <StatTile label="Owed on cards & loans"><Money minor={data.liabilities_minor} currency={data.base_currency} /></StatTile>
      </div>
      {data.unconverted_wallets.length > 0 && (
        <p className="mb-4 text-[13px] text-warning">Some wallets have no exchange rate to {base} yet and are left out of totals. Add a rate below.</p>
      )}
      {data.wallets.length === 0 ? (
        <Card><EmptyState icon={WalletIcon} title="No wallets yet" body="Add the places your money lives: cash, a bank account, a UPI app, a card." action={<Button size="sm" onClick={() => setAdding(true)}><Plus /> Add wallet</Button>} /></Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {data.wallets.map((w) => (
            <Card key={w.id} className="p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[15px] font-semibold">{w.name}</p>
                  <p className="text-[12.5px] text-subtle">{label[w.kind] ?? w.kind} · {w.currency}</p>
                </div>
                <span className="size-3 rounded-full" style={{ background: w.color ?? "var(--accent)" }} aria-hidden="true" />
              </div>
              <p className="mt-4 text-[24px] font-semibold tracking-[-0.02em]"><Money minor={w.balance_minor} currency={w.currency} tone={w.balance_minor < 0 ? "negative" : undefined} /></p>
              {w.currency !== data.base_currency && <p className="text-[12.5px] text-subtle">{w.base_balance_minor === null ? `No ${data.base_currency} rate yet` : <Money minor={w.base_balance_minor} currency={data.base_currency} estimated />}</p>}
              {w.credit_limit_minor ? <p className="mt-1 text-[12.5px] text-subtle">Limit <Money minor={w.credit_limit_minor} currency={w.currency} /></p> : null}
              <div className="mt-4 flex flex-wrap items-center gap-2">
                {w.last_reconciled ? <Badge tone="positive">Reconciled {w.last_reconciled.date}</Badge> : <Badge>Not reconciled</Badge>}
                <div className="ml-auto flex">
                  <Button size="sm" variant="ghost" onClick={() => setReconciling(w)}><Scale /> Reconcile</Button>
                  <Button size="icon" variant="ghost" aria-label={`Archive ${w.name}`} onClick={() => confirm(`Archive ${w.name}? Its history stays in your records.`) && archive.mutate(w.id)}><Archive /></Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
      <FxRates base={data.base_currency} />
      <AddWallet open={adding} onOpenChange={setAdding} base={data.base_currency} />
      <Reconcile wallet={reconciling} onClose={() => setReconciling(null)} />
    </>
  );
}

function AddWallet({ open, onOpenChange, base }: { open: boolean; onOpenChange: (v: boolean) => void; base: string }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState("bank");
  const [currency, setCurrency] = useState(base);
  const [opening, setOpening] = useState("0");
  const [openingDate, setOpeningDate] = useState(todayIso());
  const [limit, setLimit] = useState("");
  const [err, setErr] = useState<string>();
  const create = useApiMutation<object>("POST", "/wallets", { invalidate: LEDGER_DEPENDENTS, success: "Wallet added", onSuccess: () => { onOpenChange(false); setName(""); } });
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  function submit(e: FormEvent) {
    e.preventDefault();
    const minor = parseSignedMoney(opening || "0", exp);
    const lim = limit ? parseSignedMoney(limit, exp) : null;
    if (!name.trim()) return setErr("Give the wallet a name.");
    if (minor === null || (limit && (lim === null || lim < 0))) return setErr("Check the amounts.");
    setErr(undefined);
    create.mutate({ name: name.trim(), kind, currency, opening_balance_minor: minor, opening_date: openingDate, ...(lim ? { credit_limit_minor: lim } : {}) });
  }
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Add wallet" description="For cards and loans, enter what you owe as a negative opening balance.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name" htmlFor="w-name" error={err}><Input id="w-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoFocus /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type" htmlFor="w-kind"><Select id="w-kind" value={kind} onChange={(e) => setKind(e.target.value)}>{WALLET_KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
          <Field label="Currency" htmlFor="w-ccy"><Select id="w-ccy" value={currency} onChange={(e) => setCurrency(e.target.value)}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</Select></Field>
          <Field label="Opening balance" htmlFor="w-open"><Input id="w-open" inputMode="decimal" value={opening} onChange={(e) => setOpening(e.target.value)} /></Field>
          <Field label="As of" htmlFor="w-date"><Input id="w-date" type="date" value={openingDate} onChange={(e) => setOpeningDate(e.target.value)} /></Field>
        </div>
        {kind === "credit_card" && <Field label="Credit limit (optional)" htmlFor="w-limit"><Input id="w-limit" inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} /></Field>}
        <p className="text-[12.5px] text-subtle">FINORA never asks for bank passwords, card numbers, CVVs, UPI PINs or OTPs.</p>
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" loading={create.isPending}>Add wallet</Button></div>
      </form>
    </Modal>
  );
}

type ReconcileResult = { computed_balance_minor: number; statement_balance_minor: number; difference_minor: number; currency: string; reconciled: boolean };
function Reconcile({ wallet, onClose }: { wallet: Wallet | null; onClose: () => void }) {
  return (
    <Modal open={!!wallet} onOpenChange={(v) => !v && onClose()} title={`Reconcile ${wallet?.name ?? ""}`} description="Compare FINORA's balance with your statement. Applying adds a single, labelled adjustment.">
      {wallet && <ReconcileBody key={wallet.id} wallet={wallet} onClose={onClose} />}
    </Modal>
  );
}

function ReconcileBody({ wallet, onClose }: { wallet: Wallet; onClose: () => void }) {
  const [amount, setAmount] = useState("");
  const [asOf, setAsOf] = useState(todayIso());
  const [result, setResult] = useState<ReconcileResult | null>(null);
  const [busy, setBusy] = useState(false);
  const apply = useApiMutation<object, ReconcileResult>("POST", `/wallets/${wallet.id}/reconcile`, { invalidate: LEDGER_DEPENDENTS, success: "Wallet reconciled", onSuccess: onClose });
  async function check(e: FormEvent) {
    e.preventDefault();
    const minor = parseSignedMoney(amount, CURRENCY_EXPONENTS[wallet.currency] ?? 2);
    if (minor === null) return toast.error("Enter the statement balance.");
    setBusy(true);
    try { setResult(await api<ReconcileResult>(`/wallets/${wallet.id}/reconcile`, { method: "POST", json: { statement_balance_minor: minor, as_of: asOf, apply: false } })); }
    catch (err) { toast.error(err instanceof ApiError ? err.message : "Failed"); }
    finally { setBusy(false); }
  }
  return (
    <form onSubmit={check} className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <Field label={`Statement balance (${wallet.currency})`} htmlFor="r-amt"><Input id="r-amt" inputMode="decimal" value={amount} onChange={(e) => { setAmount(e.target.value); setResult(null); }} autoFocus /></Field>
        <Field label="On date" htmlFor="r-date"><Input id="r-date" type="date" value={asOf} onChange={(e) => { setAsOf(e.target.value); setResult(null); }} /></Field>
      </div>
      {result && (
        <div className="rounded-[var(--radius-md)] bg-bg-sunken p-3 text-[14px]">
          <p>FINORA: <Money minor={result.computed_balance_minor} currency={result.currency} /> · Statement: <Money minor={result.statement_balance_minor} currency={result.currency} /></p>
          <p className="mt-1 font-medium">{result.difference_minor === 0 ? "They match." : <>Difference: <Money minor={result.difference_minor} currency={result.currency} sign tone="auto" /></>}</p>
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
        {result ? <Button type="button" loading={apply.isPending} onClick={() => apply.mutate({ statement_balance_minor: result.statement_balance_minor, as_of: asOf, apply: true })}>{result.difference_minor ? "Apply adjustment" : "Mark reconciled"}</Button>
          : <Button type="submit" loading={busy}>Compare</Button>}
      </div>
    </form>
  );
}

function FxRates({ base }: { base: string }) {
  const rates = useApi<Rate[]>("/fx/rates");
  const [quote, setQuote] = useState("USD");
  const [rate, setRate] = useState("");
  const [date, setDate] = useState(todayIso());
  const add = useApiMutation<object, { conversions_filled?: number }>("POST", "/fx/rates", { invalidate: ["/fx", ...LEDGER_DEPENDENTS], success: (r) => `Rate saved${r.conversions_filled ? ` · ${r.conversions_filled} amounts converted` : ""}`, onSuccess: () => setRate("") });
  const refresh = useApiMutation<undefined, { count: number; source: string }>("POST", "/fx/refresh", { invalidate: ["/fx", ...LEDGER_DEPENDENTS], success: (r) => `Fetched ${r.count} reference rates (${r.source})` });
  return (
    <Card spotlight={false} className="mt-6 pb-5">
      <CardHeader title="Exchange rates" description={`Used to show other currencies in ${base}. Converted amounts are always marked as estimates.`}
        action={<Button size="sm" variant="ghost" onClick={() => refresh.mutate(undefined)} loading={refresh.isPending}><RefreshCw /> Fetch latest</Button>} />
      <form className="mt-4 flex flex-wrap items-end gap-2 px-6" onSubmit={(e) => { e.preventDefault(); if (!/^\d+(\.\d+)?$/.test(rate)) return toast.error("Enter a rate like 83.25"); add.mutate({ base: quote, quote: base, rate, date }); }}>
        <Field label="1 unit of" htmlFor="fx-q"><Select id="fx-q" value={quote} onChange={(e) => setQuote(e.target.value)}>{CURRENCIES.filter((c) => c !== base).map((c) => <option key={c}>{c}</option>)}</Select></Field>
        <ArrowRightLeft className="mb-3.5 size-4 text-subtle" />
        <Field label={`equals (${base})`} htmlFor="fx-r"><Input id="fx-r" inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} className="w-32" /></Field>
        <Field label="on" htmlFor="fx-d"><Input id="fx-d" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Button type="submit" size="md" loading={add.isPending}>Save rate</Button>
      </form>
      {rates.data && rates.data.length > 0 && (
        <ul className="mt-4 divide-y divide-border px-6 text-[13.5px]">
          {rates.data.slice(0, 12).map((r, i) => <li key={r.id ?? i} className="flex gap-3 py-2"><span className="tabular">{r.date}</span><span>1 {r.base} = {r.rate} {r.quote}</span><span className="ml-auto text-subtle">{r.source}</span></li>)}
        </ul>
      )}
    </Card>
  );
}
