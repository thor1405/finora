"use client";

import { forwardRef, type HTMLAttributes, type PointerEvent } from "react";
import { cn } from "@/lib/utils";

/** Glass card with an optional cursor-following spotlight. */
export const Card = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement> & { spotlight?: boolean }>(
  function Card({ className, spotlight = true, onPointerMove, onPointerLeave, ...props }, ref) {
    function move(e: PointerEvent<HTMLDivElement>) {
      onPointerMove?.(e);
      if (!spotlight || e.pointerType !== "mouse") return;
      const r = e.currentTarget.getBoundingClientRect();
      e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
      e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
      e.currentTarget.style.setProperty("--spot-opacity", "1");
    }
    function leave(e: PointerEvent<HTMLDivElement>) {
      onPointerLeave?.(e);
      e.currentTarget.style.setProperty("--spot-opacity", "0");
    }
    return (
      <div
        ref={ref}
        className={cn("glass rounded-[var(--radius-xl)]", spotlight && "spotlight", className)}
        onPointerMove={move}
        onPointerLeave={leave}
        {...props}
      />
    );
  },
);

export function CardHeader({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 px-6 pt-5">
      <div>
        <h2 className="text-[15px] font-semibold tracking-tight text-fg">{title}</h2>
        {description && <p className="mt-0.5 text-[13px] text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}
