"use client";

import { Eye, EyeOff, Lock } from "lucide-react";
import { forwardRef, useState } from "react";
import { Input, type InputProps } from "@/components/ui/input";

export const PasswordInput = forwardRef<HTMLInputElement, Omit<InputProps, "type">>(function PasswordInput(props, ref) {
  const [show, setShow] = useState(false);
  return (
    <Input
      ref={ref}
      type={show ? "text" : "password"}
      leading={<Lock />}
      trailing={
        <button
          type="button"
          onClick={() => setShow((s) => !s)}
          className="text-subtle hover:text-fg [&_svg]:size-4"
          aria-label={show ? "Hide password" : "Show password"}
          aria-pressed={show}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      }
      {...props}
    />
  );
});
