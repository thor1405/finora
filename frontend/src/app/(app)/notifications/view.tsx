"use client";

import { Bell, CheckCheck, Trash2 } from "lucide-react";
import Link from "next/link";
import { EmptyState } from "@/components/finance/empty-state";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useApi, useApiMutation } from "@/hooks/use-api";
import { relativeTime } from "@/lib/format";

export type Notif = { id: string; kind: string; title: string; body: string; severity: "info" | "warning" | "critical" | "success"; link: string | null; read: boolean; created_at: string };

export function NotificationsView() {
  const list = useApi<{ items: Notif[]; unread: number }>("/notifications");
  const read = useApiMutation<{ ids?: string[] }>("POST", "/notifications/read", { invalidate: ["/notifications"] });
  const remove = useApiMutation<string>("DELETE", (id) => `/notifications/${id}`, { invalidate: ["/notifications"] });
  if (!list.data) return <PageSkeleton />;
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Notifications" description={`${list.data.unread} unread`} actions={list.data.unread > 0 && <Button size="sm" variant="secondary" onClick={() => read.mutate({})}><CheckCheck /> Mark all read</Button>} />
      {list.data.items.length === 0 ? <Card><EmptyState icon={Bell} title="All caught up" body="Budget alerts, bill reminders, briefings and agent suggestions show up here." /></Card> : (
        <ul className="space-y-2">
          {list.data.items.map((n) => (
            <li key={n.id} className={`glass flex gap-3 rounded-[var(--radius-lg)] px-4 py-3 ${n.read ? "opacity-70" : ""}`}>
              <span className={`mt-1.5 size-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-accent"}`} aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="flex flex-wrap items-center gap-2 text-[14px] font-medium">{n.title}{n.severity !== "info" && <Badge tone={n.severity === "critical" ? "negative" : n.severity === "warning" ? "warning" : "positive"}>{n.severity}</Badge>}{!n.read && <span className="sr-only">(unread)</span>}</p>
                <p className="text-[13.5px] text-muted">{n.body}</p>
                <p className="mt-1 text-[12px] text-subtle">{relativeTime(n.created_at)}{n.link && <> · <Link href={n.link} className="text-accent underline" onClick={() => !n.read && read.mutate({ ids: [n.id] })}>Open</Link></>}</p>
              </div>
              {!n.read && <Button size="icon" variant="ghost" aria-label="Mark read" onClick={() => read.mutate({ ids: [n.id] })}><CheckCheck /></Button>}
              <Button size="icon" variant="ghost" aria-label="Delete" onClick={() => remove.mutate(n.id)}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
