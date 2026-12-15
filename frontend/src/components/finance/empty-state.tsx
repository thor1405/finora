import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function EmptyState({ icon: Icon, title, body, action, className }: { icon: LucideIcon; title: string; body?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 px-6 py-12 text-center", className)}>
      <span className="grid size-12 place-items-center rounded-2xl bg-accent-soft text-accent"><Icon className="size-5" /></span>
      <div>
        <p className="text-[15px] font-semibold">{title}</p>
        {body && <p className="mx-auto mt-1 max-w-sm text-[14px] text-muted">{body}</p>}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div role="alert" className="rounded-[var(--radius-lg)] border border-negative/30 bg-[color-mix(in_oklch,var(--negative)_8%,transparent)] p-4 text-[14px]">
      <p className="font-medium text-negative">Couldn&apos;t load this.</p>
      <p className="mt-1 text-muted">{error instanceof Error ? error.message : "Something went wrong."}</p>
      {retry && <button type="button" onClick={retry} className="mt-2 text-[13px] font-medium text-accent underline">Try again</button>}
    </div>
  );
}

export function StatTile({ label, children, hint, className }: { label: string; children: ReactNode; hint?: ReactNode; className?: string }) {
  return (
    <div className={cn("glass rounded-[var(--radius-xl)] p-5", className)}>
      <p className="text-[13px] text-muted">{label}</p>
      <div className="mt-1.5 text-[24px] font-semibold tracking-[-0.02em]">{children}</div>
      {hint && <div className="mt-1 text-[12.5px] text-subtle">{hint}</div>}
    </div>
  );
}

export function EstimateNote({ children }: { children: ReactNode }) {
  return <p className="text-[12.5px] text-subtle"><span className="font-medium text-muted">Estimate.</span> {children}</p>;
}
