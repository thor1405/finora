"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Download, FileLock2, Search, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/finance/empty-state";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { invalidatePrefixes, upload, useApi, useApiMutation } from "@/hooks/use-api";
import { API_BASE, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

type Doc = { id: string; filename: string; content_type: string; size: number; kind: string; tags: string[]; expires_on: string | null; note: string | null; transaction_id: string | null; created_at: string };
type Docs = { items: Doc[]; expiring: Doc[]; kinds: string[] };

function size(n: number) { return n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`; }

export function VaultView() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [kindFilter, setKindFilter] = useState("");
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  if (kindFilter) params.set("kind", kindFilter);
  const docs = useApi<Docs>(`/documents?${params}`);
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState("other");
  const [tags, setTags] = useState("");
  const [expires, setExpires] = useState("");
  const [busy, setBusy] = useState(false);
  const remove = useApiMutation<string>("DELETE", (id) => `/documents/${id}`, { invalidate: ["/documents"], success: "Deleted permanently" });

  async function send() {
    if (!file) return toast.error("Choose a file.");
    setBusy(true);
    try {
      const form = new FormData();
      form.set("file", file); form.set("kind", kind); form.set("tags", tags); if (expires) form.set("expires_on", expires);
      const r = await upload<{ duplicate: boolean }>("/documents", form);
      toast.success(r.duplicate ? "You already stored this file." : "Stored and encrypted.");
      setFile(null); setTags(""); setExpires("");
      invalidatePrefixes(qc, ["/documents"]);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Upload failed."); } finally { setBusy(false); }
  }

  if (!docs.data) return <PageSkeleton />;
  const kinds = docs.data.kinds;
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Document vault" description="Receipts, warranties, statements and tax papers — each file encrypted with its own key." />
      {docs.data.expiring.length > 0 && <p className="mb-4 rounded-[var(--radius-md)] bg-[color-mix(in_oklch,var(--warning)_10%,transparent)] p-3 text-[13.5px]">Expiring within 30 days: {docs.data.expiring.map((d) => `${d.filename} (${d.expires_on})`).join(", ")}</p>}
      <Card spotlight={false} className="mb-4 grid gap-3 p-5 sm:grid-cols-4">
        <Field label="File" htmlFor="v-file" className="sm:col-span-2" hint="PDF, images, CSV, TXT or EML."><input id="v-file" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.csv,.txt,.eml" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-[14px] file:mr-3 file:rounded-lg file:border-0 file:bg-accent-soft file:px-3 file:py-2 file:text-accent" /></Field>
        <Field label="Type" htmlFor="v-kind"><Select id="v-kind" value={kind} onChange={(e) => setKind(e.target.value)}>{kinds.map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}</Select></Field>
        <Field label="Expires (warranty, policy…)" htmlFor="v-exp"><Input id="v-exp" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} /></Field>
        <Field label="Tags" htmlFor="v-tags" className="sm:col-span-3"><Input id="v-tags" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="laptop, 2026" /></Field>
        <div className="flex items-end"><Button onClick={send} loading={busy} className="w-full"><Upload /> Upload</Button></div>
      </Card>
      <div className="mb-3 flex gap-2"><Input aria-label="Search documents" leading={<Search />} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, tag or note" /><Select aria-label="Filter type" value={kindFilter} onChange={(e) => setKindFilter(e.target.value)} className="w-44"><option value="">All types</option>{kinds.map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}</Select></div>
      {docs.data.items.length === 0 ? <Card><EmptyState icon={FileLock2} title="No documents" /></Card> : (
        <Card spotlight={false} className="overflow-hidden">
          <ul className="divide-y divide-border">
            {docs.data.items.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-[13.5px]">
                <FileLock2 className="size-4 text-accent" />
                <div className="min-w-0 flex-1"><p className="truncate font-medium">{d.filename}</p><p className="text-[12px] text-subtle">{size(d.size)} · {formatDateTime(d.created_at, { dateStyle: "medium" })}{d.expires_on ? ` · expires ${d.expires_on}` : ""}</p></div>
                <Badge>{d.kind.replace("_", " ")}</Badge>{d.tags.map((t) => <Badge key={t}>#{t}</Badge>)}{d.transaction_id && <Badge tone="accent">linked</Badge>}
                <a href={`${API_BASE}/documents/${d.id}/download`} className="grid size-9 place-items-center rounded-lg text-subtle hover:bg-accent-soft hover:text-fg" aria-label={`Download ${d.filename}`}><Download className="size-4" /></a>
                <Button size="icon" variant="ghost" aria-label={`Delete ${d.filename}`} onClick={() => confirm(`Delete ${d.filename} permanently?`) && remove.mutate(d.id)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
