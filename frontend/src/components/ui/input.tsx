import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
  leading?: ReactNode;
  trailing?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { className, invalid, leading, trailing, ...props },
  ref,
) {
  return (
    <div
      className={cn(
        "group flex h-11 w-full items-center gap-2 rounded-[var(--radius-md)] border bg-bg-sunken/60 px-3 transition-[border-color,box-shadow] duration-200",
        "focus-within:border-accent focus-within:shadow-[0_0_0_4px_var(--accent-soft)]",
        invalid ? "border-negative" : "border-border-strong",
        className,
      )}
    >
      {leading && <span className="text-subtle [&_svg]:size-4">{leading}</span>}
      <input
        ref={ref}
        aria-invalid={invalid || undefined}
        className="h-full w-full bg-transparent text-[15px] text-fg outline-none placeholder:text-subtle"
        {...props}
      />
      {trailing}
    </div>
  );
});
