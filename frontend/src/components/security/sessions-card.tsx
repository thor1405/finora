"use client";

import { AnimatePresence, motion } from "motion/react";
import { Monitor, Smartphone } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useRevokeOthers, useRevokeSession, useSessions } from "@/hooks/use-security";
import { describeDevice, formatDateTime, relativeTime } from "@/lib/format";
import { spring } from "@/lib/motion";

export function SessionsCard() {
  const { data, isPending, isError } = useSessions();
  const revoke = useRevokeSession();
  const revokeOthers = useRevokeOthers();
  const others = (data ?? []).filter((s) => !s.current).length;

  return (
    <Card spotlight={false} className="pb-4">
      <CardHeader
        title="Active sessions"
        description="Devices currently signed in to your account."
        action={
          others > 0 ? (
            <Button size="sm" variant="outline" loading={revokeOthers.isPending} onClick={() => revokeOthers.mutate(undefined, { onSuccess: (r) => toast.success(`Signed out ${r.revoked} other session${r.revoked === 1 ? "" : "s"}`) })}>
              Sign out others
            </Button>
          ) : null
        }
      />
      <ul className="mt-4 divide-y divide-border">
        {isPending && [0, 1].map((i) => <li key={i} className="px-6 py-3"><Skeleton className="h-10" /></li>)}
        {isError && <li className="px-6 py-3 text-[14px] text-negative">Couldn&apos;t load sessions.</li>}
        <AnimatePresence initial={false}>
          {data?.map((s) => {
            const mobile = /Android|iPhone|iPad/.test(s.user_agent ?? "");
            return (
              <motion.li key={s.id} layout exit={{ opacity: 0, height: 0 }} transition={spring.smooth} className="flex items-center gap-4 px-6 py-3">
                <span className="grid size-9 place-items-center rounded-xl bg-bg-sunken text-muted">{mobile ? <Smartphone className="size-4" /> : <Monitor className="size-4" />}</span>
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 text-[14px] font-medium">
                    {describeDevice(s.user_agent)} {s.current && <Badge tone="accent">This device</Badge>}
                  </p>
                  <p className="truncate text-[13px] text-muted" title={formatDateTime(s.created_at)}>
                    {s.ip_address ?? "Unknown IP"} · active {relativeTime(s.last_seen_at)}
                  </p>
                </div>
                {!s.current && (
                  <Button size="sm" variant="ghost" loading={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id, { onSuccess: () => toast.success("Session signed out") })}>
                    Sign out
                  </Button>
                )}
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ul>
    </Card>
  );
}
