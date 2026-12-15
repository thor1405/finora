"use client";

import { Switch as SwitchPrimitive } from "radix-ui";
import { motion } from "motion/react";
import { spring } from "@/lib/motion";
import { cn } from "@/lib/utils";

export function Switch({
  checked,
  onCheckedChange,
  disabled,
  id,
  label,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  disabled?: boolean;
  id?: string;
  label?: string;
}) {
  return (
    <SwitchPrimitive.Root
      id={id}
      aria-label={label}
      checked={checked}
      onCheckedChange={onCheckedChange}
      disabled={disabled}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors duration-200 disabled:opacity-50",
        checked ? "border-accent bg-accent" : "border-border-strong bg-bg-sunken",
      )}
    >
      <SwitchPrimitive.Thumb asChild>
        <motion.span
          layout
          transition={spring.snappy}
          className={cn(
            "block size-[18px] rounded-full shadow-sm",
            checked ? "ml-[22px] bg-accent-fg" : "ml-[2px] bg-fg/80",
          )}
        />
      </SwitchPrimitive.Thumb>
    </SwitchPrimitive.Root>
  );
}
