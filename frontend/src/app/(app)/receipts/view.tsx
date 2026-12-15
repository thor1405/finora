"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Camera, CheckCircle2, FileText, ScanLine } from "lucide-react";
import { toast } from "sonner";
import { DraftEditor, draftFromMinor, draftToBody, type Draft } from "@/components/finance/draft-editor";
import { EmptyState } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { invalidatePrefixes, LEDGER_DEPENDENTS, upload, useApi, useBaseCurrency, useWallets } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";

type Parsed = { merchant: string | null; date: string; total_minor: number | null; tax_minor: number; currency: string; payment_method: string | null;
  items: { name: string; quantity: number; amount_minor: number }[]; warnings: string[]; category_id?: string | null; category_name?: string | null };
type ReceiptT = { id: string; document_id: string | null; method: string | null; status: "draft" | "confirmed"; text: string | null; parsed: Parsed | null; transaction_id: string | null; created_at: string; ocr_message: string | null };

export function ReceiptsView() {
  const qc = useQueryClient();
  const list = useApi<{ items: ReceiptT[]; ocr: { images: boolean; reason: string | null } }>("/receipts");
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function scan() {
    if (!file) return toast.error("Choose a photo or PDF of the receipt.");
    setBusy(true);
    try {
      const form = new FormData();
      form.set("file", file);
      if (text.trim()) form.set("text", text.trim());
      const r = await upload<ReceiptT>("/receipts", form);
      if (r.ocr_message) toast.warning(r.ocr_message);
      else toast.success("Receipt read — review it below.");
      setFile(null); setText("");
      invalidatePrefixes(qc, ["/receipts", "/documents"]);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Upload failed."); }
    finally { setBusy(false); }
  }

  if (!list.data) return <PageSkeleton />;
  const drafts = list.data.items.filter((r) => r.status === "draft");
  const done = list.data.items.filter((r) => r.status === "confirmed");
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Receipts" description="Scan a receipt, check what was read, then save it as a transaction. The original is kept encrypted in your vault." />
      {!list.data.ocr.images && <p className="mb-4 rounded-[var(--radius-md)] bg-bg-sunken p-3 text-[13px] text-muted"><b>Photo OCR isn&apos;t available on this server.</b> {list.data.ocr.reason} PDFs with real text still work, and you can paste the receipt text for any photo.</p>}
      <Card spotlight={false} className="p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Receipt photo or PDF" htmlFor="rc-file" hint="JPEG, PNG, WebP or PDF.">
            <input id="rc-file" type="file" accept="image/*,application/pdf" capture="environment" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="block w-full text-[14px] file:mr-3 file:rounded-lg file:border-0 file:bg-accent-soft file:px-3 file:py-2 file:text-accent" />
          </Field>
          <Field label="Receipt text (optional)" htmlFor="rc-text" hint="Paste or type the text if the photo can't be read.">
            <textarea id="rc-text" rows={3} value={text} onChange={(e) => setText(e.target.value)} className="w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 px-3 py-2 text-[14px] outline-none focus:border-accent" />
          </Field>
        </div>
        <div className="mt-3 flex justify-end"><Button onClick={scan} loading={busy}><Camera /> Scan receipt</Button></div>
      </Card>

      <div className="mt-6 space-y-4">
        {drafts.length === 0 && done.length === 0 && <Card><EmptyState icon={ScanLine} title="No receipts yet" body="Scanned receipts wait here for your review — nothing is recorded until you confirm." /></Card>}
        {drafts.map((r) => <ReceiptDraft key={r.id} r={r} />)}
        {done.length > 0 && (
          <Card spotlight={false} className="pb-4">
            <CardHeader title="Saved receipts" />
            <ul className="mt-3 divide-y divide-border px-6 text-[13.5px]">
              {done.slice(0, 30).map((r) => <li key={r.id} className="flex items-center gap-2 py-2"><CheckCircle2 className="size-4 text-positive" />{r.parsed?.merchant ?? "Receipt"}<span className="text-subtle">{r.parsed?.date}</span>
                <span className="ml-auto">{r.parsed?.total_minor ? <Money minor={r.parsed.total_minor} currency={r.parsed.currency} /> : null}</span></li>)}
            </ul>
          </Card>
        )}
      </div>
    </div>
  );
}

function ReceiptDraft({ r }: { r: ReceiptT }) {
  const qc = useQueryClient();
  const base = useBaseCurrency();
  const { data: w } = useWallets();
  const p = r.parsed;
  const [draft, setDraft] = useState<Draft>({
    key: `receipt-${r.id}`, kind: "expense", amount: draftFromMinor(p?.total_minor, p?.currency ?? base), currency: p?.currency ?? base, date: p?.date ?? r.created_at.slice(0, 10), time: null,
    description: p?.merchant ?? "", merchant: p?.merchant ?? "", payment_method: p?.payment_method ?? "", wallet_id: w?.wallets[0]?.id ?? "", to_wallet_id: "", category_id: p?.category_id ?? "", tags: ["receipt"],
  });
  const [text, setText] = useState(r.text ?? "");
  const [showText, setShowText] = useState(!p);
  const [busy, setBusy] = useState(false);

  async function reparse() {
    setBusy(true);
    try { await api(`/receipts/${r.id}/text`, { method: "POST", json: { text } }); invalidatePrefixes(qc, ["/receipts"]); toast.success("Re-read the text."); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Failed"); } finally { setBusy(false); }
  }
  async function confirm() {
    const { body, error } = draftToBody({ ...draft, wallet_id: draft.wallet_id || w?.wallets[0]?.id || "" });
    if (error) return toast.error(error);
    const items = p?.items?.map((i) => ({ name: i.name, quantity: i.quantity, amount_minor: i.amount_minor })) ?? [];
    setBusy(true);
    try { await api(`/receipts/${r.id}/confirm`, { method: "POST", json: { ...body, items } }); invalidatePrefixes(qc, ["/receipts", ...LEDGER_DEPENDENTS]); toast.success("Saved as a transaction."); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Failed"); } finally { setBusy(false); }
  }

  return (
    <Card spotlight={false} className="space-y-3 p-5">
      <div className="flex flex-wrap items-center gap-2"><FileText className="size-4 text-accent" /><p className="font-medium">{p?.merchant ?? "Receipt"}</p><Badge tone="warning">Needs review</Badge><Badge>{r.method ?? "no text"}</Badge></div>
      {r.ocr_message && <p className="text-[13px] text-warning">{r.ocr_message}</p>}
      {p?.warnings.map((w2) => <p key={w2} className="text-[13px] text-warning">{w2}</p>)}
      <DraftEditor draft={draft} onChange={setDraft} />
      {p && p.items.length > 0 && (
        <details className="text-[13px]"><summary className="cursor-pointer text-muted">{p.items.length} line items{p.tax_minor ? " · tax included" : ""}</summary>
          <ul className="mt-2 space-y-1">{p.items.map((i, k) => <li key={k} className="flex gap-2"><span>{i.quantity > 1 ? `${i.quantity} × ` : ""}{i.name}</span><span className="ml-auto"><Money minor={i.amount_minor} currency={p.currency} /></span></li>)}</ul>
        </details>
      )}
      <button type="button" className="text-[13px] text-accent underline" onClick={() => setShowText(!showText)}>{showText ? "Hide text" : "Fix the text it read"}</button>
      {showText && (
        <div className="space-y-2">
          <textarea aria-label="Receipt text" rows={6} value={text} onChange={(e) => setText(e.target.value)} className="w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 px-3 py-2 font-mono text-[13px] outline-none focus:border-accent" />
          <Button size="sm" variant="secondary" onClick={reparse} loading={busy} disabled={!text.trim()}>Re-read text</Button>
        </div>
      )}
      <div className="flex justify-end"><Button onClick={confirm} loading={busy}>Save transaction</Button></div>
    </Card>
  );
}
