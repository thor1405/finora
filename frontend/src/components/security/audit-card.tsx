"use client";

import { Card, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuditLog } from "@/hooks/use-security";
import { AUDIT_LABELS, describeDevice, formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

export function AuditCard() {
  const { data, isPending, isError } = useAuditLog(25);
  return (
    <Card spotlight={false} className="pb-4">
      <CardHeader title="Security activity" description="A tamper-evident record of sign-ins and account changes." />
      <ol className="mt-4 max-h-[420px] overflow-y-auto">
        {isPending && [0, 1, 2].map((i) => <li key={i} className="px-6 py-2"><Skeleton className="h-8" /></li>)}
        {isError && <li className="px-6 py-2 text-[14px] text-negative">Couldn&apos;t load activity.</li>}
        {data?.length === 0 && <li className="px-6 py-6 text-center text-[14px] text-muted">No activity yet.</li>}
        {data?.map((e) => {
          const risky = e.action === "auth.login_failed" || e.action === "2fa.disabled";
          return (
            <li key={e.id} className="flex items-start gap-3 px-6 py-2.5">
              <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", risky ? "bg-negative" : "bg-accent")} aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="text-[14px]">{AUDIT_LABELS[e.action] ?? e.action}</p>
                <p className="truncate text-[12px] text-subtle">
                  {formatDateTime(e.created_at)} · {e.ip_address ?? "—"} · {describeDevice(e.user_agent)}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
