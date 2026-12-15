"use client";

import { AnimatePresence, motion } from "motion/react";
import { Mail, User } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AuthCard } from "@/components/auth/auth-card";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordStrength } from "@/components/auth/password-strength";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useRegister } from "@/hooks/use-session";
import { ApiError } from "@/lib/api";

const MIN_LENGTH = 12; // mirrors FINORA_PASSWORD_MIN_LENGTH; server enforces the real policy

export function RegisterForm() {
  const router = useRouter();
  const register = useRegister();
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErrors({});
    setFormError(null);
    if (form.password.length < MIN_LENGTH) {
      setErrors({ password: `Use at least ${MIN_LENGTH} characters.` });
      return;
    }
    try {
      await register.mutateAsync({ email: form.email, password: form.password, full_name: form.full_name || undefined });
      router.replace("/onboarding");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "weak_password") setErrors({ password: err.message });
        else if (err.code === "email_taken") setErrors({ email: err.message });
        else if (err.code === "validation_error") setErrors(err.fieldErrors);
        else setFormError(err.message);
      } else setFormError("Something went wrong. Please try again.");
    }
  }

  return (
    <AuthCard
      title="Create your account"
      subtitle="Set up your personal financial operating system in under a minute."
      footer={<>Already have an account? <Link href="/login" className="text-accent underline decoration-accent/40 underline-offset-4 hover:decoration-accent">Sign in</Link></>}
    >
      <form onSubmit={submit} noValidate className="space-y-5">
        <Field label="Name (optional)" htmlFor="full_name" error={errors.full_name}>
          <Input id="full_name" autoComplete="name" leading={<User />} value={form.full_name} onChange={set("full_name")} maxLength={120} />
        </Field>
        <Field label="Email" htmlFor="email" error={errors.email}>
          <Input id="email" type="email" autoComplete="email" required leading={<Mail />} invalid={!!errors.email} value={form.email} onChange={set("email")} placeholder="you@example.com" />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password}>
          <PasswordInput id="password" autoComplete="new-password" required invalid={!!errors.password} value={form.password} onChange={set("password")} />
        </Field>
        <PasswordStrength password={form.password} minLength={MIN_LENGTH} />
        <AnimatePresence>
          {formError && (
            <motion.p role="alert" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="text-[13px] text-negative">
              {formError}
            </motion.p>
          )}
        </AnimatePresence>
        <Button type="submit" size="lg" className="w-full" loading={register.isPending} disabled={!form.email || !form.password}>
          Create account
        </Button>
        <p className="text-center text-[12px] leading-relaxed text-subtle">
          FINORA will never ask for your bank password, UPI PIN, card CVV or OTP.
        </p>
      </form>
    </AuthCard>
  );
}
