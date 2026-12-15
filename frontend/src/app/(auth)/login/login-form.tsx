"use client";

import { AnimatePresence, motion } from "motion/react";
import { ArrowLeft, Mail, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { AuthCard } from "@/components/auth/auth-card";
import { PasswordInput } from "@/components/auth/password-input";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useLogin } from "@/hooks/use-session";
import { ApiError } from "@/lib/api";
import { ease } from "@/lib/motion";
import { safeNext } from "@/lib/safe-redirect";

type Step = "password" | "totp" | "recovery";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const login = useLogin();
  const [step, setStep] = useState<Step>("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const codeRef = useRef<HTMLInputElement>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const user = await login.mutateAsync({
        email,
        password,
        totp_code: step === "totp" ? code : undefined,
        recovery_code: step === "recovery" ? code : undefined,
      });
      const fallback = user.preferences?.onboarding_completed ? "/dashboard" : "/onboarding";
      router.replace(safeNext(params.get("next"), fallback));
    } catch (err) {
      if (err instanceof ApiError && err.code === "two_factor_required") {
        setStep("totp");
        setCode("");
        setTimeout(() => codeRef.current?.focus(), 50);
        return;
      }
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    }
  }

  return (
    <AuthCard
      title={step === "password" ? "Welcome back" : "Two-step verification"}
      subtitle={
        step === "password"
          ? "Sign in to your financial operating system."
          : step === "totp"
            ? "Enter the 6-digit code from your authenticator app."
            : "Enter one of your saved recovery codes. Each code works once."
      }
      footer={
        step === "password" ? (
          <>New to FINORA? <Link href="/register" className="text-accent underline decoration-accent/40 underline-offset-4 hover:decoration-accent">Create an account</Link></>
        ) : null
      }
    >
      <form onSubmit={submit} noValidate className="space-y-5">
        <AnimatePresence mode="wait" initial={false}>
          {step === "password" ? (
            <motion.div key="pw" initial={{ opacity: 0, x: -16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -16 }} transition={{ duration: 0.25, ease: ease.outExpo }} className="space-y-5">
              <Field label="Email" htmlFor="email">
                <Input id="email" type="email" autoComplete="email" required leading={<Mail />} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
              </Field>
              <Field label="Password" htmlFor="password">
                <PasswordInput id="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
            </motion.div>
          ) : (
            <motion.div key={step} initial={{ opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 16 }} transition={{ duration: 0.25, ease: ease.outExpo }} className="space-y-4">
              <Field label={step === "totp" ? "Authentication code" : "Recovery code"} htmlFor="code">
                <Input
                  ref={codeRef}
                  id="code"
                  inputMode={step === "totp" ? "numeric" : "text"}
                  autoComplete="one-time-code"
                  maxLength={step === "totp" ? 6 : 11}
                  leading={<ShieldCheck />}
                  value={code}
                  onChange={(e) => setCode(step === "totp" ? e.target.value.replace(/\D/g, "") : e.target.value)}
                  placeholder={step === "totp" ? "000000" : "xxxxx-xxxxx"}
                  className="tabular tracking-[0.3em]"
                />
              </Field>
              <div className="flex items-center justify-between text-[13px]">
                <button type="button" onClick={() => { setStep("password"); setError(null); }} className="inline-flex items-center gap-1 text-muted hover:text-fg">
                  <ArrowLeft className="size-3.5" /> Back
                </button>
                <button type="button" onClick={() => { setStep(step === "totp" ? "recovery" : "totp"); setCode(""); setError(null); }} className="text-accent underline decoration-accent/40 underline-offset-4 hover:decoration-accent">
                  {step === "totp" ? "Use a recovery code" : "Use authenticator app"}
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        <AnimatePresence>
          {error && (
            <motion.p role="alert" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="rounded-lg bg-[color-mix(in_oklch,var(--negative)_12%,transparent)] px-3 py-2 text-[13px] text-negative">
              {error}
            </motion.p>
          )}
        </AnimatePresence>

        <Button type="submit" className="w-full" size="lg" loading={login.isPending} disabled={!email || !password || (step !== "password" && code.length < 6)}>
          {step === "password" ? "Sign in" : "Verify and sign in"}
        </Button>
      </form>
    </AuthCard>
  );
}
