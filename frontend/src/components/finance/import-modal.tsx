"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Modal } from "@/components/ui/modal";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { invalidatePrefixes, LEDGER_DEPENDENTS, upload, useWallets } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/money";

type PreviewRow = {
  row: number; date: string | null; description: string; kind: "expense" | "income"; amount_minor: number | null; currency: string;
  errors: string[]; idempotency_key?: string; already_imported?: boolean; possible_duplicate?: boolean; category_id?: string | null; category_name?: string | null;
};
type Preview = { wallet_id: string; rows: PreviewRow[]; summary: { total_rows: number; valid: number; errors: number; already_imported: number; possible_duplicates: number } };

/** Statement import (CSV/Excel/PDF), pasted bank SMS alerts, or .eml e-mail alerts. Always previewed before anything is saved. */
export function ImportModal({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Import transactions" description="Nothing is saved until you review the preview and confirm." wide>
      {open && <ImportBody done={() => onOpenChange(false)} />}
    </Modal>
  );
}

function ImportBody({ done }: { done: () => void }) {
  const qc = useQueryClient();
  const { data } = useWallets();
  const [mode, setMode] = useState<"file" | "alerts" | "eml">("file");
  const [walletId, setWalletId] = useState("");
  const [dayfirst, setDayfirst] = useState(true);
  const [text, setText] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [skip, setSkip] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const wallet = walletId || data?.wallets[0]?.id || "";

  async function run() {
    setBusy(true);
    try {
      let p: Preview;
      if (mode === "alerts") p = await api<Preview>("/imports/alerts/preview", { method: "POST", json: { wallet_id: wallet, text, dayfirst } });
      else {
        if (!files?.length) { toast.error("Choose a file first."); return; }
        const form = new FormData();
        form.set("wallet_id", wallet);
        if (mode === "file") { form.set("dayfirst", String(dayfirst)); form.set("file", files[0]); p = await upload<Preview>("/imports/preview", form); }
        else { for (const f of Array.from(files)) form.append("files", f); p = await upload<Preview>("/imports/eml/preview", form); }
      }
      setPreview(p);
      setSkip(new Set(p.rows.filter((r) => r.errors.length || r.already_imported || r.possible_duplicate).map((r) => r.row)));
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Couldn't read that.");
    } finally {
      setBusy(false);
    }
  }

  async function commit() {
    if (!preview) return;
    const rows = preview.rows.filter((r) => !skip.has(r.row) && !r.errors.length && r.idempotency_key && r.amount_minor && r.date)
      .map((r) => ({ row: r.row, date: r.date, description: r.description, kind: r.kind, amount_minor: r.amount_minor, category_id: r.category_id ?? null, idempotency_key: r.idempotency_key }));
    if (!rows.length) { toast.error("Select at least one row."); return; }
    setBusy(true);
    try {
      const res = await api<{ created: number; skipped_existing: number }>("/imports/commit", { method: "POST", json: { wallet_id: preview.wallet_id, rows } });
      toast.success(`Imported ${res.created} transaction${res.created === 1 ? "" : "s"}${res.skipped_existing ? `, ${res.skipped_existing} already existed` : ""}.`);
      invalidatePrefixes(qc, LEDGER_DEPENDENTS);
      done();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  }

  if (preview) {
    const s = preview.summary;
    return (
      <div className="space-y-4">
        <p className="text-[13.5px] text-muted">{s.total_rows} rows · {s.valid} valid · {s.errors} with problems · {s.already_imported} already imported · {s.possible_duplicates} possible duplicates. Unticked rows are skipped.</p>
        <div className="max-h-[50vh] overflow-auto rounded-[var(--radius-md)] border border-border">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0 bg-bg-elevated text-left text-muted"><tr><th className="px-2 py-2"><span className="sr-only">Include</span></th><th className="px-2">Date</th><th className="px-2">Description</th><th className="px-2">Category</th><th className="px-2 text-right">Amount</th></tr></thead>
            <tbody>
              {preview.rows.map((r) => (
                <tr key={r.row} className="border-t border-border align-top">
                  <td className="px-2 py-1.5"><input type="checkbox" aria-label={`Include row ${r.row}`} disabled={!!r.errors.length} checked={!skip.has(r.row)}
                    onChange={(e) => setSkip((old) => { const n = new Set(old); if (e.target.checked) n.delete(r.row); else n.add(r.row); return n; })} /></td>
                  <td className="px-2 py-1.5 tabular">{r.date ?? "—"}</td>
                  <td className="px-2 py-1.5">{r.description}
                    {r.errors.map((er) => <span key={er} className="block text-negative">{er}</span>)}
                    {r.already_imported && <Badge>already imported</Badge>} {r.possible_duplicate && <Badge tone="warning">possible duplicate</Badge>}</td>
                  <td className="px-2 py-1.5 text-muted">{r.category_name ?? "—"}</td>
                  <td className={`px-2 py-1.5 text-right tabular ${r.kind === "income" ? "text-positive" : ""}`}>{r.amount_minor ? formatMoney(r.kind === "income" ? r.amount_minor : -r.amount_minor, r.currency) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setPreview(null)}>Back</Button>
          <Button onClick={commit} loading={busy}>Import {preview.rows.filter((r) => !skip.has(r.row) && !r.errors.length).length} rows</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <Segmented label="Source" value={mode} onChange={setMode} options={[{ value: "file", label: "Statement file" }, { value: "alerts", label: "Paste SMS alerts" }, { value: "eml", label: "E-mail alerts (.eml)" }]} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Into wallet" htmlFor="imp-wallet">
          <Select id="imp-wallet" value={wallet} onChange={(e) => setWalletId(e.target.value)}>
            {data?.wallets.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.currency})</option>)}
          </Select>
        </Field>
        {mode !== "eml" && (
          <Field label="Date format" htmlFor="imp-dayfirst">
            <Select id="imp-dayfirst" value={dayfirst ? "1" : "0"} onChange={(e) => setDayfirst(e.target.value === "1")}>
              <option value="1">Day first (31/12/2026)</option><option value="0">Month first (12/31/2026)</option>
            </Select>
          </Field>
        )}
      </div>
      {mode === "alerts" ? (
        <Field label="Bank alert messages" htmlFor="imp-text" hint="Paste one or more debit/credit alerts. OTPs and promotional messages are ignored. Nothing is sent outside FINORA.">
          <textarea id="imp-text" rows={7} value={text} onChange={(e) => setText(e.target.value)} className="w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 px-3 py-2 text-[14px] outline-none focus:border-accent" />
        </Field>
      ) : (
        <Field label={mode === "file" ? "CSV, Excel (.xlsx) or text-based PDF statement" : "Saved alert e-mails (.eml)"} htmlFor="imp-file"
          hint={mode === "file" ? "Password-protected and scanned PDFs aren't supported — export CSV from your bank instead." : "Forward or save bank alert e-mails as .eml. FINORA never asks for your e-mail password."}>
          <input id="imp-file" type="file" multiple={mode === "eml"} accept={mode === "file" ? ".csv,.xlsx,.xls,.pdf,.txt" : ".eml"} onChange={(e) => setFiles(e.target.files)}
            className="block w-full text-[14px] file:mr-3 file:rounded-lg file:border-0 file:bg-accent-soft file:px-3 file:py-2 file:text-accent" />
        </Field>
      )}
      <div className="flex justify-end gap-2"><Button variant="ghost" onClick={done}>Cancel</Button><Button onClick={run} loading={busy} disabled={!wallet}>Preview</Button></div>
    </div>
  );
}
