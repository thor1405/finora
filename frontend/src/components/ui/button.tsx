"use client";

import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import { forwardRef, useRef, type ButtonHTMLAttributes, type PointerEvent } from "react";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";
import { Spinner } from "./spinner";

const buttonVariants = cva(
  "relative inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-[var(--radius-md)] text-sm font-medium transition-[background-color,color,box-shadow,transform,opacity] duration-200 ease-[var(--ease-standard)] disabled:pointer-events-none disabled:opacity-50 active:scale-[0.98] [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary:
          "bg-accent text-accent-fg shadow-[0_8px_24px_-12px_var(--accent)] hover:bg-accent-strong",
        secondary: "border border-border-strong bg-bg-elevated/90 text-fg backdrop-blur hover:bg-bg-elevated",
        ghost: "text-muted hover:bg-accent-soft hover:text-fg",
        outline: "border border-border-strong text-fg hover:bg-accent-soft",
        danger: "bg-negative text-white hover:opacity-90",
      },
      size: {
        sm: "h-8 px-3 text-[13px]",
        md: "h-10 px-4",
        lg: "h-12 px-6 text-[15px]",
        icon: "size-9",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
  /** Subtle magnetic pull toward the cursor (disabled in minimal motion mode). */
  magnetic?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, asChild, loading, magnetic, disabled, children, onPointerMove, onPointerLeave, ...props },
  ref,
) {
  const localRef = useRef<HTMLButtonElement | null>(null);
  const motionMode = useUi((s) => s.motionMode);
  const magnetOn = magnetic && motionMode !== "minimal";
  const Comp = asChild ? Slot.Root : "button";

  function handleMove(e: PointerEvent<HTMLButtonElement>) {
    onPointerMove?.(e);
    if (!magnetOn || e.pointerType !== "mouse") return;
    const el = e.currentTarget;
    const r = el.getBoundingClientRect();
    const x = (e.clientX - r.left - r.width / 2) * 0.18;
    const y = (e.clientY - r.top - r.height / 2) * 0.28;
    el.style.transform = `translate3d(${x}px, ${y}px, 0)`;
  }
  function handleLeave(e: PointerEvent<HTMLButtonElement>) {
    onPointerLeave?.(e);
    if (magnetOn) e.currentTarget.style.transform = "";
  }

  return (
    <Comp
      ref={(node: HTMLButtonElement | null) => {
        localRef.current = node;
        if (typeof ref === "function") ref(node);
        else if (ref) ref.current = node;
      }}
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      onPointerMove={handleMove}
      onPointerLeave={handleLeave}
      {...props}
    >
      {asChild ? (
        children
      ) : (
        <>
          {loading && <Spinner className="size-4" />}
          {children}
        </>
      )}
    </Comp>
  );
});

export { buttonVariants };
