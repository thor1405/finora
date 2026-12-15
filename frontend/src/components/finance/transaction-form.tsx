"use client";

import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { invalidatePrefixes, LEDGER_DEPENDENTS, useCategories, useWallets } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { minorToDecimalString } from "@/lib/money";
import { CURRENCY_EXPONENTS } from "@/lib/money";
import { newIdempotencyKey, parseMoneyInput, PAYMENT_METHODS, todayIso, type Txn, type TxnInput } from "@/lib/finance";
import { enqueue } from "@/lib/offline-queue";

type Kind = "expense" | "income" | "transfer";

/** Create or edit a transaction. New entries made offline go to the device queue. */
export function TransactionForm({ open, onOpenChange, initial }: { open: boolean; onOpenChange: (v: boolean) => void; initial?: Txn | null }) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={initial ? "Edit transaction" : "New transaction"} wide>
      {open && <FormBody key={initial?.id ?? "new"} initial={initial ?? null} done={() => onOpenChange(false)} />}
    </Modal>
  );
}

function FormBody({ initial, done }: { initial: Txn | null; done: () => void }) {
  const qc = useQueryClient();
  const { data: walletData } = useWallets();
  const { data: categories } = useCategories();
  const wallets = walletData?.wallets ?? [];
  const [kind, setKind] = useState<Kind>(initial && ["expense", "income", "transfer"].includes(initial.kind) ? (initial.kind as Kind) : "expense");
  const [walletId, setWalletId] = useState(initial?.wallet_id ?? "");
  const wallet = wallets.find((w) => w.id === (walletId || wallets[0]?.id));
  const currency = initial?.currency ?? wallet?.currency ?? "INR";
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  const [amount, setAmount] = useState(initial ? minorToDecimalString(initial.amount_minor, currency) : "");
  const [toWallet, setToWallet] = useState(initial?.to_wallet_id ?? "");
  const [toAmount, setToAmount] = useState("");
  const [categoryId, setCategoryId] = useState(initial?.category_id ?? "");
  const [date, setDate] = useState(initial?.date ?? todayIso());
  const [time, setTime] = useState(initial?.time ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [merchant, setMerchant] = useState(initial?.merchant ?? "");
  const [method, setMethod] = useState(initial?.payment_method ?? "");
  const [tags, setTags] = useState((initial?.tags ?? []).join(", "));
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [impulse, setImpulse] = useState(initial?.impulse ?? false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [idemKey] = useState(() => newIdempotencyKey());

  const target = wallets.find((w) => w.id === toWallet);
  const crossCurrency = kind === "transfer" && target && wallet && target.currency !== wallet.currency;
  const cats = (categories ?? []).filter((c) => kind !== "transfer" && c.kind === kind);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const next: Record<string, string> = {};
    const minor = parseMoneyInput(amount, exp);
    if (!minor) next.amount = `Enter an amount like 250${exp ? ".50" : ""}.`;
    if (!wallet) next.wallet = "Choose a wallet.";
    if (kind === "transfer" && !toWallet) next.to_wallet = "Choose where the money goes.";
    if (kind === "transfer" && toWallet === wallet?.id) next.to_wallet = "Pick a different wallet.";
    const toMinor = crossCurrency ? parseMoneyInput(toAmount, CURRENCY_EXPONENTS[target!.currency] ?? 2) : null;
    if (crossCurrency && !toMinor) next.to_amount = `Enter the amount received in ${target!.currency}.`;
    setErrors(next);
    if (Object.keys(next).length || !minor || !wallet) return;

    const body: TxnInput = {
      kind, amount_minor: minor, wallet_id: wallet.id, date, time: time || null,
      to_wallet_id: kind === "transfer" ? toWallet : null, ...(toMinor ? { to_amount_minor: toMinor } : {}),
      category_id: kind === "transfer" ? null : categoryId || null, description: description.trim() || null,
      merchant: merchant.trim() || null, payment_method: method || null,
      tags: tags.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 20), notes: notes.trim() || null, impulse,
    } as TxnInput;

    setBusy(true);
    try {
      if (initial) {
        await api(`/transactions/${initial.id}`, { method: "PATCH", json: { ...body, expected_version: initial.version } });
        toast.success("Transaction updated");
      } else {
        if (typeof navigator !== "undefined" && !navigator.onLine) {
          await enqueue({ ...body, idempotency_key: idemKey });
          toast.info("You're offline — saved on this device and will sync when you reconnect.");
          done();
          return;
        }
        const t = await api<Txn>("/transactions", { method: "POST", json: { ...body, idempotency_key: idemKey } });
        if (t.possible_duplicates?.length) toast.warning("Saved. It looks similar to an existing transaction — check for duplicates.");
        else toast.success(t.replayed ? "Already saved" : "Transaction saved");
      }
      invalidatePrefixes(qc, LEDGER_DEPENDENTS);
      done();
    } catch (err) {
      if (err instanceof ApiError && err.code === "network_error" && !initial) {
        await enqueue({ ...body, idempotency_key: idemKey });
        toast.info("Couldn't reach FINORA — saved on this device and will sync later.");
        done();
      } else if (err instanceof ApiError) {
        setErrors(err.fieldErrors);
        toast.error(err.code === "version_conflict" ? "Someone changed this transaction. Reload and try again." : err.message);
      }
    } finally {
      setBusy(false);
    }
  }

  if (!wallets.length) return <p className="text-[14px] text-muted">Add a wallet first — transactions always belong to a wallet.</p>;

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Segmented<Kind> label="Type" value={kind} onChange={setKind} options={[{ value: "expense", label: "Expense" }, { value: "income", label: "Income" }, { value: "transfer", label: "Transfer" }]} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={`Amount (${currency})`} htmlFor="tx-amount" error={errors.amount ?? errors.amount_minor}>
          <Input id="tx-amount" inputMode="decimal" autoFocus value={amount} onChange={(e) => setAmount(e.target.value)} invalid={!!(errors.amount ?? errors.amount_minor)} placeholder="0.00" />
        </Field>
        <Field label={kind === "transfer" ? "From wallet" : "Wallet"} htmlFor="tx-wallet" error={errors.wallet ?? errors.wallet_id}>
          <Select id="tx-wallet" value={wallet?.id ?? ""} onChange={(e) => setWalletId(e.target.value)}>
            {wallets.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.currency})</option>)}
          </Select>
        </Field>
        {kind === "transfer" ? (
          <>
            <Field label="To wallet" htmlFor="tx-to" error={errors.to_wallet ?? errors.to_wallet_id}>
              <Select id="tx-to" value={toWallet} onChange={(e) => setToWallet(e.target.value)}>
                <option value="">Choose…</option>
                {wallets.filter((w) => w.id !== wallet?.id).map((w) => <option key={w.id} value={w.id}>{w.name} ({w.currency})</option>)}
              </Select>
            </Field>
            {crossCurrency && (
              <Field label={`Amount received (${target!.currency})`} htmlFor="tx-to-amount" error={errors.to_amount} hint="What actually arrived — FINORA stores the rate you got.">
                <Input id="tx-to-amount" inputMode="decimal" value={toAmount} onChange={(e) => setToAmount(e.target.value)} />
              </Field>
            )}
          </>
        ) : (
          <Field label="Category" htmlFor="tx-cat" hint={!categoryId ? "Leave blank and FINORA will suggest one." : undefined}>
            <Select id="tx-cat" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              <option value="">Auto-categorise</option>
              {cats.filter((c) => !c.parent_id).map((c) => (
                <optgroup key={c.id} label={c.name}>
                  <option value={c.id}>{c.name}</option>
                  {cats.filter((s) => s.parent_id === c.id).map((s) => <option key={s.id} value={s.id}>— {s.name}</option>)}
                </optgroup>
              ))}
            </Select>
          </Field>
        )}
        <Field label="Date" htmlFor="tx-date" error={errors.date}>
          <Input id="tx-date" type="date" value={date} max="2100-12-31" onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label="Time (optional)" htmlFor="tx-time">
          <Input id="tx-time" type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        </Field>
        <Field label="Description" htmlFor="tx-desc">
          <Input id="tx-desc" value={description} maxLength={300} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Weekly groceries" />
        </Field>
        {kind !== "transfer" && (
          <Field label="Merchant" htmlFor="tx-merchant">
            <Input id="tx-merchant" value={merchant} maxLength={120} onChange={(e) => setMerchant(e.target.value)} />
          </Field>
        )}
        <Field label="Payment method" htmlFor="tx-method">
          <Select id="tx-method" value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="">Not specified</option>
            {PAYMENT_METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
        </Field>
        <Field label="Tags" htmlFor="tx-tags" hint="Comma separated">
          <Input id="tx-tags" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="trip, work" />
        </Field>
      </div>
      <Field label="Notes (encrypted)" htmlFor="tx-notes">
        <textarea id="tx-notes" value={notes} maxLength={2000} onChange={(e) => setNotes(e.target.value)} rows={2}
          className="w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 px-3 py-2 text-[15px] outline-none focus:border-accent focus:shadow-[0_0_0_4px_var(--accent-soft)]" />
      </Field>
      {kind === "expense" && (
        <label className="flex items-center gap-2 text-[14px] text-muted">
          <input type="checkbox" checked={impulse} onChange={(e) => setImpulse(e.target.checked)} className="size-4 accent-[var(--accent)]" /> This was an impulse buy
        </label>
      )}
      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="ghost" onClick={done}>Cancel</Button>
        <Button type="submit" loading={busy}>{initial ? "Save changes" : "Save transaction"}</Button>
      </div>
    </form>
  );
}
