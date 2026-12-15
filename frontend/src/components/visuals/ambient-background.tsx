"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

/**
 * Slow mesh-gradient backdrop with fine grain and a cursor-responsive light.
 * Pure CSS + one rAF-throttled pointer listener; no canvas, negligible cost.
 */
export function AmbientBackground({ className, interactive = true }: { className?: string; interactive?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const motionMode = useUi((s) => s.motionMode);

  useEffect(() => {
    if (!interactive || motionMode === "minimal") return;
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    const onMove = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        el.style.setProperty("--lx", `${(e.clientX / window.innerWidth) * 100}%`);
        el.style.setProperty("--ly", `${(e.clientY / window.innerHeight) * 100}%`);
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
    };
  }, [interactive, motionMode]);

  return (
    <div ref={ref} aria-hidden="true" className={cn("grain pointer-events-none fixed inset-0 -z-10 overflow-hidden", className)}>
      <div className="absolute inset-0 bg-bg" />
      <div
        className="absolute -inset-[20%] opacity-70 blur-3xl motion-safe:animate-[drift_38s_ease-in-out_infinite_alternate] dark:opacity-60"
        style={{
          background:
            "radial-gradient(40% 35% at 20% 15%, oklch(from var(--accent) l c h / .18), transparent 70%)," +
            "radial-gradient(35% 30% at 85% 10%, oklch(from var(--teal) l c h / .14), transparent 70%)," +
            "radial-gradient(45% 40% at 70% 90%, oklch(from var(--violet) l c h / .12), transparent 70%)",
        }}
      />
      <div
        className="absolute inset-0 transition-[background] duration-700"
        style={{ background: "radial-gradient(600px circle at var(--lx, 50%) var(--ly, 20%), oklch(from var(--accent) l c h / .06), transparent 60%)" }}
      />
      <style>{`@keyframes drift{0%{transform:translate3d(0,0,0) rotate(0deg)}100%{transform:translate3d(-4%,3%,0) rotate(8deg)}}`}</style>
    </div>
  );
}
