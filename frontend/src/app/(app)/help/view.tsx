"use client";

import { CheckCircle2, CircleDashed, CircleSlash, Download, HelpCircle, Keyboard, ShieldCheck, WifiOff } from "lucide-react";
import { PageHeader } from "@/components/shell/page-header";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { useApi } from "@/hooks/use-api";

type Integration = { key: string; name: string; status: "available" | "configured" | "not_configured" | "not_implemented" | "not_available" | "not_supported" | string; cost: string; note?: string };
const ICON: Record<string, typeof CheckCircle2> = { available: CheckCircle2, configured: CheckCircle2 };

export function HelpView() {
  const integrations = useApi<Integration[]>("/integrations", { staleTime: 300_000 });
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader title="Help" description="How FINORA works, what's connected, and what isn't." />
      <Card spotlight={false} className="pb-5">
        <CardHeader title="Integrations" description="Honest status of every connection. Paid services are marked." />
        <ul className="mt-3 divide-y divide-border px-6 text-[13.5px]">
          {integrations.data?.map((i) => {
            const Icon = ICON[i.status] ?? (i.status === "not_configured" ? CircleDashed : CircleSlash);
            return (
              <li key={i.key} className="flex items-start gap-3 py-2.5">
                <Icon className={`mt-0.5 size-4 ${ICON[i.status] ? "text-positive" : "text-subtle"}`} />
                <div className="flex-1"><p className="font-medium">{i.name}</p>{i.note && <p className="text-muted">{i.note}</p>}</div>
                <Badge tone={ICON[i.status] ? "positive" : "neutral"}>{i.status.replace(/_/g, " ")}</Badge>{i.cost !== "free" && <Badge tone="warning">{i.cost}</Badge>}
              </li>
            );
          })}
        </ul>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card spotlight={false} className="p-5 text-[13.5px]"><p className="flex items-center gap-2 font-semibold"><WifiOff className="size-4 text-accent" /> Offline</p>
          <p className="mt-2 text-muted">Install FINORA from your browser menu to use it like an app. If you add a transaction while offline it is kept on this device (IndexedDB) and synced when you&apos;re back — each entry carries a unique key, so syncing twice never creates duplicates. Charts and balances need a connection.</p></Card>
        <Card spotlight={false} className="p-5 text-[13.5px]"><p className="flex items-center gap-2 font-semibold"><ShieldCheck className="size-4 text-accent" /> Privacy & safety</p>
          <p className="mt-2 text-muted">FINORA never asks for bank passwords, card numbers, CVVs, UPI PINs or OTPs. Notes, memories and documents are encrypted. Nothing is sent to an AI provider unless an administrator configures one and you switch on consent in Settings.</p></Card>
        <Card spotlight={false} className="p-5 text-[13.5px]"><p className="flex items-center gap-2 font-semibold"><Keyboard className="size-4 text-accent" /> Shortcuts</p>
          <p className="mt-2 text-muted">Ctrl/⌘ + K opens the command palette to jump anywhere. Every chart has a table view for screen readers and exact numbers.</p></Card>
        <Card spotlight={false} className="p-5 text-[13.5px]"><p className="flex items-center gap-2 font-semibold"><Download className="size-4 text-accent" /> Your data</p>
          <p className="mt-2 text-muted">Export statements from Reports (PDF, Excel, CSV) and a full account export from Security. Deleting your account removes everything, including vault files.</p></Card>
      </div>
      <Card spotlight={false} className="p-5 text-[13.5px]"><p className="flex items-center gap-2 font-semibold"><HelpCircle className="size-4 text-accent" /> About estimates</p>
        <p className="mt-2 text-muted">Forecasts, the health score, simulations, affordability and converted currencies are estimates from your own history and are always labelled. They are not financial advice and not a credit score.</p></Card>
    </div>
  );
}
