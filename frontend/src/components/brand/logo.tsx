import { cn } from "@/lib/utils";

/** FINORA mark: an ascending arc (growth) resolving into a point (clarity). */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("size-7", className)} aria-hidden="true">
      <defs>
        <linearGradient id="finora-g" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="var(--teal)" />
          <stop offset="1" stopColor="var(--accent)" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="var(--bg-elevated)" stroke="var(--border-strong)" />
      <path d="M8 22.5c3.2-.2 5.6-1.9 7.3-5.1 1.6-3 3.5-5.6 8.7-6.4" fill="none" stroke="url(#finora-g)" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M10 15.5h7" stroke="var(--text-muted)" strokeWidth="2" strokeLinecap="round" opacity=".55" />
      <circle cx="24" cy="11" r="2.2" fill="var(--accent)" />
    </svg>
  );
}

export function Logo({ className, compact }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      {!compact && <span className="text-[15px] font-semibold tracking-[0.22em] text-fg">FINORA</span>}
    </span>
  );
}
