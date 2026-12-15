import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const badge = cva("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium tracking-wide", {
  variants: {
    tone: {
      neutral: "bg-bg-sunken text-muted border border-border",
      accent: "bg-accent-soft text-accent",
      positive: "bg-[color-mix(in_oklch,var(--positive)_14%,transparent)] text-positive",
      negative: "bg-[color-mix(in_oklch,var(--negative)_14%,transparent)] text-negative",
      warning: "bg-[color-mix(in_oklch,var(--warning)_16%,transparent)] text-warning",
      violet: "bg-[color-mix(in_oklch,var(--violet)_14%,transparent)] text-violet",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...props }: HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ tone }), className)} {...props} />;
}
