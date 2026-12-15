"use client";

import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useCategories, useWallets } from "@/hooks/use-api";
import { minorToDecimalString, CURRENCY_EXPONENTS } from "@/lib/money";
import { parseMoneyInput, PAYMENT_METHODS } from "@/lib/finance";

export type Draft = {
  key: string; kind: "expense" | "income" | "transfer"; amount: string; currency: string; date: string; time: string | null;
  description: string; merchant: string; payment_method: string; wallet_id: string; to_wallet_id: string; category_id: string; tags: string[];
};

export function draftFromMinor(minor: number | null | undefined, currency: string) {
  return minor ? minorToDecimalString(minor, currency) : "";
}

/** Converts an edited draft to an API transaction body. Returns an error string when incomplete. */
export function draftToBody(d: Draft): { body?: Record<string, unknown>; error?: string } {
  const minor = parseMoneyInput(d.amount, CURRENCY_EXPONENTS[d.currency] ?? 2);
  if (!minor) return { error: "Amount missing" };
  if (!d.wallet_id) return { error: "Choose a wallet" };
  if (d.kind === "transfer" && !d.to_wallet_id) return { error: "Choose the destination wallet" };
  return {
    body: {
      kind: d.kind, amount_minor: minor, wallet_id: d.wallet_id, date: d.date, ...(d.time ? { time: d.time } : {}),
      ...(d.kind === "transfer" ? { to_wallet_id: d.to_wallet_id } : { category_id: d.category_id || undefined }),
      description: d.description || undefined, merchant: d.merchant || undefined, payment_method: d.payment_method || undefined,
      tags: d.tags, idempotency_key: d.key,
    },
  };
}

/** Inline editor row for a parsed (voice/receipt) transaction draft. */
export function DraftEditor({ draft, onChange }: { draft: Draft; onChange: (d: Draft) => void }) {
  const { data: w } = useWallets();
  const { data: cats } = useCategories();
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => onChange({ ...draft, [k]: v });
  const id = draft.key.slice(-6);
  return (
    <div className="grid gap-2 sm:grid-cols-6">
      <Select aria-label="Type" value={draft.kind} onChange={(e) => set("kind", e.target.value as Draft["kind"])}>
        <option value="expense">Expense</option><option value="income">Income</option><option value="transfer">Transfer</option>
      </Select>
      <Input aria-label="Amount" id={`amt-${id}`} inputMode="decimal" value={draft.amount} onChange={(e) => set("amount", e.target.value)} placeholder="Amount" invalid={!draft.amount} />
      <Input aria-label="Description" value={draft.description} onChange={(e) => set("description", e.target.value)} placeholder="Description" className="sm:col-span-2" />
      <Input aria-label="Date" type="date" value={draft.date} onChange={(e) => set("date", e.target.value)} className="sm:col-span-2" />
      <Select aria-label="Wallet" value={draft.wallet_id} onChange={(e) => set("wallet_id", e.target.value)} className="sm:col-span-2">
        <option value="">Wallet…</option>{w?.wallets.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
      </Select>
      {draft.kind === "transfer" ? (
        <Select aria-label="To wallet" value={draft.to_wallet_id} onChange={(e) => set("to_wallet_id", e.target.value)} className="sm:col-span-2">
          <option value="">To wallet…</option>{w?.wallets.filter((x) => x.id !== draft.wallet_id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </Select>
      ) : (
        <Select aria-label="Category" value={draft.category_id} onChange={(e) => set("category_id", e.target.value)} className="sm:col-span-2">
          <option value="">Auto-categorise</option>{cats?.filter((c) => c.kind === draft.kind).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
      )}
      <Select aria-label="Payment method" value={draft.payment_method} onChange={(e) => set("payment_method", e.target.value)} className="sm:col-span-2">
        <option value="">Payment method…</option>{PAYMENT_METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </Select>
    </div>
  );
}
