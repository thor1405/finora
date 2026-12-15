"use client";

import { useState } from "react";
import { toast } from "sonner";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordStrength } from "@/components/auth/password-strength";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { useChangePassword } from "@/hooks/use-security";
import { ApiError } from "@/lib/api";

export function PasswordCard() {
  const change = useChangePassword();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<{ field: "current" | "next"; msg: string } | null>(null);

  return (
    <Card spotlight={false} className="pb-6">
      <CardHeader title="Password" description="Changing your password signs out all other devices." />
      <form
        className="mt-5 grid gap-4 px-6 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          change.mutate(
            { current_password: current, new_password: next },
            {
              onSuccess: (r) => {
                setCurrent("");
                setNext("");
                toast.success(r.other_sessions_revoked ? `Password changed. ${r.other_sessions_revoked} other session(s) signed out.` : "Password changed");
              },
              onError: (err) => {
                if (err instanceof ApiError && err.code === "invalid_credentials") setError({ field: "current", msg: err.message });
                else setError({ field: "next", msg: err instanceof ApiError ? err.message : "Couldn't change password" });
              },
            },
          );
        }}
      >
        <Field label="Current password" htmlFor="cur-pw" error={error?.field === "current" ? error.msg : undefined}>
          <PasswordInput id="cur-pw" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label="New password" htmlFor="new-pw" error={error?.field === "next" ? error.msg : undefined}>
          <PasswordInput id="new-pw" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <div className="sm:col-span-2"><PasswordStrength password={next} minLength={12} /></div>
        <div><Button type="submit" loading={change.isPending} disabled={!current || next.length < 12}>Update password</Button></div>
      </form>
    </Card>
  );
}
