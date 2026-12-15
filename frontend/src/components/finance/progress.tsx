import { cn } from "@/lib/utils";

/** Thin progress bar; status adds an icon-free text label elsewhere, colour is never the only signal. */
export function Progress({ value, status, className, label }: { value: number; status?: "ok" | "warning" | "at_risk" | "over"; className?: string; label: string }) {
  const pct = Math.max(0, Math.min(100, value));
  const color = status === "over" ? "var(--negative)" : status === "at_risk" || status === "warning" ? "var(--warning)" : "var(--accent)";
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100} className={cn("h-2 overflow-hidden rounded-full bg-[var(--chart-grid)]", className)}>
      <div className="h-full rounded-full transition-[width] duration-700" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

export const STATUS_LABEL: Record<string, { text: string; tone: "positive" | "warning" | "negative" | "neutral" }> = {
  ok: { text: "On track", tone: "positive" }, warning: { text: "Close to limit", tone: "warning" }, at_risk: { text: "At risk", tone: "warning" }, over: { text: "Over", tone: "negative" },
  on_track: { text: "On track", tone: "positive" }, behind: { text: "Behind", tone: "warning" }, not_started: { text: "Not started", tone: "neutral" }, completed: { text: "Completed", tone: "positive" },
  no_deadline: { text: "No deadline", tone: "neutral" }, overdue: { text: "Overdue", tone: "negative" },
};
