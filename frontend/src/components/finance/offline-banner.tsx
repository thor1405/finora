"use client";

import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CloudOff, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { invalidatePrefixes, LEDGER_DEPENDENTS } from "@/hooks/use-api";
import { formatMoney } from "@/lib/money";
import { discard, flushQueue, readQueue, subscribeQueue, type Queued } from "@/lib/offline-queue";

/** Shows transactions saved on this device while offline, syncs them when the connection returns. */
export function OfflineQueueBanner() {
  const qc = useQueryClient();
  const [items, setItems] = useState<Queued[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    readQueue().then((q) => alive && setItems(q));
    const unsub = subscribeQueue(setItems);
    const online = async () => {
      const r = await flushQueue();
      if (r.sent) { toast.success(`Synced ${r.sent} offline transaction${r.sent > 1 ? "s" : ""}.`); invalidatePrefixes(qc, LEDGER_DEPENDENTS); }
      if (r.failed) toast.error(`${r.failed} offline transaction${r.failed > 1 ? "s were" : " was"} rejected. Review them below.`);
    };
    window.addEventListener("online", online);
    if (navigator.onLine) void online();
    return () => { alive = false; unsub(); window.removeEventListener("online", online); };
  }, [qc]);

  if (!items.length) return null;
  async function sync() {
    setBusy(true);
    const r = await flushQueue();
    setBusy(false);
    if (r.sent) invalidatePrefixes(qc, LEDGER_DEPENDENTS);
    toast[r.failed ? "error" : r.sent ? "success" : "info"](r.sent || r.failed ? `Synced ${r.sent}, rejected ${r.failed}.` : "Still offline — will retry automatically.");
  }
  return (
    <div className="mb-4 rounded-[var(--radius-lg)] border border-warning/40 bg-[color-mix(in_oklch,var(--warning)_8%,transparent)] p-4" role="status">
      <div className="flex flex-wrap items-center gap-3">
        <CloudOff className="size-4 text-warning" />
        <p className="text-[14px] font-medium">{items.length} transaction{items.length > 1 ? "s" : ""} waiting to sync from this device</p>
        <Button size="sm" variant="secondary" className="ml-auto" onClick={sync} loading={busy}><RefreshCw /> Sync now</Button>
      </div>
      <ul className="mt-3 space-y-1.5 text-[13px]">
        {items.map((q) => (
          <li key={q.key} className="flex items-center gap-2">
            <span className="tabular">{q.body.date}</span>
            <span className="truncate text-muted">{q.body.description || q.body.merchant || q.body.kind}</span>
            <span className="tabular">{formatMoney(q.body.amount_minor, (q.body as { currency?: string }).currency ?? "INR")}</span>
            {q.error && <span className="text-negative">— {q.error}</span>}
            <button type="button" className="ml-auto text-subtle hover:text-negative" onClick={() => discard(q.key)} aria-label="Discard queued transaction"><Trash2 className="size-3.5" /></button>
          </li>
        ))}
      </ul>
    </div>
  );
}
