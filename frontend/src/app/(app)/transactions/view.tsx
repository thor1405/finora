"use client";

import { useState } from "react";
import { History, Pencil, Plus, Receipt, Search, Trash2, Upload } from "lucide-react";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { EmptyState, ErrorState } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { TransactionForm } from "@/components/finance/transaction-form";
import { ImportModal } from "@/components/finance/import-modal";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useCategories, useWallets } from "@/hooks/use-api";
import type { Txn } from "@/lib/finance";
import { formatDateTime } from "@/lib/format";

const PAGE = 50;

export function TransactionsView() {
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [walletId, setWalletId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Txn | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [history, setHistory] = useState<string | null>(null);

  const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (q.trim()) params.set("q", q.trim());
  if (kind) params.set("kind", kind);
  if (walletId) params.set("wallet_id", walletId);
  if (categoryId) params.set("category_id", categoryId);
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  const list = useApi<{ total: number; items: Txn[] }>(`/transactions?${params}`);
  const { data: wallets } = useWallets();
  const { data: categories } = useCategories();
  const remove = useApiMutation<string>("DELETE", (id) => `/transactions/${id}`, { invalidate: LEDGER_DEPENDENTS, success: "Transaction deleted" });

  if (!wallets || !categories) return <PageSkeleton />;
  const walletName = new Map(wallets.wallets.map((w) => [w.id, w.name]));
  const catName = new Map(categories.map((c) => [c.id, c.name]));
  const reset = (fn: () => void) => { fn(); setOffset(0); };

  const groups = new Map<string, Txn[]>();
  for (const t of list.data?.items ?? []) groups.set(t.date, [...(groups.get(t.date) ?? []), t]);

  return (
    <>
      <PageHeader title="Transactions" description="Every entry is double-entry, versioned and searchable."
        actions={<div className="flex gap-2"><Button variant="secondary" size="sm" onClick={() => setImportOpen(true)}><Upload /> Import</Button><Button size="sm" onClick={() => { setEditing(null); setFormOpen(true); }}><Plus /> Add</Button></div>} />
      <div className="glass mb-4 grid gap-2 rounded-[var(--radius-xl)] p-3 sm:grid-cols-2 lg:grid-cols-6">
        <Input aria-label="Search" leading={<Search />} placeholder="Search description, merchant…" value={q} onChange={(e) => reset(() => setQ(e.target.value))} className="lg:col-span-2" />
        <Select aria-label="Type" value={kind} onChange={(e) => reset(() => setKind(e.target.value))}>
          <option value="">All types</option><option value="expense">Expenses</option><option value="income">Income</option><option value="transfer">Transfers</option><option value="refund">Refunds</option><option value="adjustment">Adjustments</option>
        </Select>
        <Select aria-label="Wallet" value={walletId} onChange={(e) => reset(() => setWalletId(e.target.value))}>
          <option value="">All wallets</option>{wallets.wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </Select>
        <Select aria-label="Category" value={categoryId} onChange={(e) => reset(() => setCategoryId(e.target.value))}>
          <option value="">All categories</option>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
        <div className="flex gap-2">
          <Input aria-label="From date" type="date" value={from} onChange={(e) => reset(() => setFrom(e.target.value))} />
          <Input aria-label="To date" type="date" value={to} onChange={(e) => reset(() => setTo(e.target.value))} />
        </div>
      </div>

      {list.error ? <ErrorState error={list.error} retry={() => list.refetch()} /> : !list.data ? <PageSkeleton /> : list.data.items.length === 0 ? (
        <div className="glass rounded-[var(--radius-xl)]">
          <EmptyState icon={Receipt} title={list.data.total === 0 && !q && !kind ? "No transactions yet" : "Nothing matches these filters"}
            body="Add one manually, speak it on the Voice page, scan a receipt or import a bank statement."
            action={<Button size="sm" onClick={() => setFormOpen(true)}><Plus /> Add transaction</Button>} />
        </div>
      ) : (
        <div className="glass overflow-hidden rounded-[var(--radius-xl)]">
          {[...groups.entries()].map(([day, items]) => (
            <section key={day}>
              <h2 className="sticky top-0 z-[1] border-b border-border bg-bg-elevated/80 px-5 py-2 text-[12.5px] font-medium text-muted backdrop-blur">
                {new Date(`${day}T00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}
              </h2>
              <ul>
                {items.map((t) => {
                  const signed = t.kind === "income" || t.kind === "refund" ? t.amount_minor : t.kind === "transfer" ? 0 : -t.amount_minor;
                  return (
                    <li key={t.id} className="group flex items-center gap-3 border-b border-border/60 px-5 py-3 last:border-0">
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[14.5px] font-medium">{t.description || t.merchant || (t.kind === "transfer" ? "Transfer" : "Untitled")}</p>
                        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[12.5px] text-subtle">
                          <span>{t.kind === "transfer" ? `${walletName.get(t.wallet_id)} → ${walletName.get(t.to_wallet_id ?? "")}` : walletName.get(t.wallet_id)}</span>
                          {t.category_id && <span>· {catName.get(t.category_id)}</span>}
                          {t.time && <span>· {t.time}</span>}
                          {t.source !== "manual" && <Badge>{t.source}</Badge>}
                          {t.impulse && <Badge tone="warning">impulse</Badge>}
                          {t.tags.map((tag) => <Badge key={tag}>#{tag}</Badge>)}
                        </p>
                      </div>
                      {t.kind === "transfer" ? <Money minor={t.amount_minor} currency={t.currency} className="text-muted" /> : <Money minor={signed} currency={t.currency} tone="auto" sign />}
                      <div className="flex opacity-60 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
                        <Button size="icon" variant="ghost" aria-label="Edit" onClick={() => { setEditing(t); setFormOpen(true); }}><Pencil /></Button>
                        <Button size="icon" variant="ghost" aria-label="History" onClick={() => setHistory(t.id)}><History /></Button>
                        <Button size="icon" variant="ghost" aria-label="Delete" onClick={() => confirm("Delete this transaction? Balances will be recalculated.") && remove.mutate(t.id)}><Trash2 /></Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
          <div className="flex items-center justify-between px-5 py-3 text-[13px] text-muted">
            <span>{offset + 1}–{Math.min(offset + PAGE, list.data.total)} of {list.data.total}</span>
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
              <Button size="sm" variant="ghost" disabled={offset + PAGE >= list.data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
            </div>
          </div>
        </div>
      )}
      <TransactionForm open={formOpen} onOpenChange={setFormOpen} initial={editing} />
      <ImportModal open={importOpen} onOpenChange={setImportOpen} />
      <RevisionsModal id={history} onClose={() => setHistory(null)} />
    </>
  );
}

type Revision = { id: string; action: string; before: Record<string, unknown> | null; after: Record<string, unknown> | null; created_at: string };
const IGNORED = new Set(["version", "updated_at", "created_at", "fingerprint", "merchant_key", "postings"]);
function changed(r: Revision): string[] {
  const keys = new Set([...Object.keys(r.before ?? {}), ...Object.keys(r.after ?? {})]);
  return [...keys].filter((k) => !IGNORED.has(k) && JSON.stringify(r.before?.[k]) !== JSON.stringify(r.after?.[k])).map((k) => k.replace(/_minor$|_id$/, "").replace(/_/g, " "));
}
function RevisionsModal({ id, onClose }: { id: string | null; onClose: () => void }) {
  const revs = useApi<Revision[]>(id ? `/transactions/${id}/revisions` : null);
  return (
    <Modal open={!!id} onOpenChange={(v) => !v && onClose()} title="Change history" description="Every edit is recorded. Notes are never shown here.">
      {!revs.data ? <p className="text-[14px] text-muted">Loading…</p> : revs.data.length === 0 ? <p className="text-[14px] text-muted">No changes recorded.</p> : (
        <ol className="space-y-2 text-[13.5px]">
          {revs.data.map((r) => (
            <li key={r.id} className="flex gap-3"><Badge>{r.action}</Badge>
              {r.action !== "create" && changed(r).length ? <span className="text-muted">{changed(r).join(", ")}</span> : null}
              <span className="ml-auto text-subtle">{formatDateTime(r.created_at)}</span></li>
          ))}
        </ol>
      )}
    </Modal>
  );
}
