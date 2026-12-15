import { Skeleton } from "@/components/ui/skeleton";

/** Shown by pages while the session (and their data) loads. */
export function PageSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-9 w-64" />
      <div className="grid gap-4 md:grid-cols-3">
        {[0, 1, 2].map((i) => <Skeleton key={i} className="h-36 rounded-[var(--radius-xl)]" />)}
      </div>
      <Skeleton className="h-72 rounded-[var(--radius-xl)]" />
    </div>
  );
}
