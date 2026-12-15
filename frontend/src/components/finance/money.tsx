import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

/** Money display. `tone="auto"` colours by sign; `sign` shows +/− explicitly. */
export function Money({
  minor, currency, className, tone, sign, compact, estimated,
}: {
  minor: number | null | undefined; currency: string; className?: string; tone?: "auto" | "positive" | "negative";
  sign?: boolean; compact?: boolean; estimated?: boolean;
}) {
  if (minor === null || minor === undefined) return <span className={cn("text-subtle", className)}>—</span>;
  const color = tone === "auto" ? (minor > 0 ? "text-positive" : minor < 0 ? "text-negative" : "") : tone === "positive" ? "text-positive" : tone === "negative" ? "text-negative" : "";
  return (
    <span className={cn("tabular whitespace-nowrap", color, className)} title={estimated ? "Converted at a stored exchange rate (estimate)" : undefined}>
      {estimated && <span aria-hidden="true">≈ </span>}
      {formatMoney(minor, currency, { compact, signDisplay: sign ? "exceptZero" : "auto" })}
      {estimated && <span className="sr-only"> (estimate)</span>}
    </span>
  );
}
