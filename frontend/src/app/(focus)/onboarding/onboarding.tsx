"use client";

import { AnimatePresence, motion } from "motion/react";
import { ArrowLeft, ArrowRight, Check, ShieldCheck, Wallet } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { LogoMark } from "@/components/brand/logo";
import { CurrencySelect, LOCALES, MotionControl, ThemeControl, TimezoneSelect } from "@/components/settings/preference-controls";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { AmbientBackground } from "@/components/visuals/ambient-background";
import { useUpdateProfile } from "@/hooks/use-security";
import { useSession, useUpdatePreferences } from "@/hooks/use-session";
import { ApiError } from "@/lib/api";
import { ease, spring } from "@/lib/motion";
import type { Preferences, User } from "@/lib/types";
import { applyTheme, useUi } from "@/stores/ui";

const STEPS = ["Welcome", "Money", "Experience", "Ready"] as const;

export function Onboarding() {
  const router = useRouter();
  const { data: user, isPending } = useSession();
  useEffect(() => {
    if (!isPending && user === null) router.replace("/login?next=/onboarding");
  }, [isPending, user, router]);
  if (!user) return <div className="min-h-dvh" />;
  return <OnboardingFlow user={user} />;
}

function OnboardingFlow({ user }: { user: User }) {
  const router = useRouter();
  const updatePrefs = useUpdatePreferences();
  const updateProfile = useUpdateProfile();
  const setMotion = useUi((s) => s.setMotionMode);
  const [step, setStep] = useState(0);
  const [dir, setDir] = useState(1);
  const [name, setName] = useState(user.full_name ?? "");
  const [prefs, setPrefs] = useState<Pick<Preferences, "base_currency" | "timezone" | "locale" | "theme" | "motion_mode">>(() => {
    const p = user.preferences;
    return {
      base_currency: p?.base_currency ?? "INR",
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || p?.timezone || "UTC",
      locale: p?.locale ?? "en-IN",
      theme: p?.theme ?? "system",
      motion_mode: p?.motion_mode ?? "balanced",
    };
  });

  // Live preview of appearance choices (syncs external DOM / store state).
  useEffect(() => {
    applyTheme(prefs.theme);
    setMotion(prefs.motion_mode);
  }, [prefs.theme, prefs.motion_mode, setMotion]);

  const go = (d: number) => { setDir(d); setStep((s) => Math.min(Math.max(s + d, 0), STEPS.length - 1)); };
  const patch = (p: Partial<typeof prefs>) => setPrefs({ ...prefs, ...p });

  async function finish() {
    try {
      if ((name.trim() || null) !== (user.full_name ?? null)) await updateProfile.mutateAsync({ full_name: name.trim() || null });
      await updatePrefs.mutateAsync({ ...prefs, onboarding_completed: true });
      router.replace("/dashboard");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.summary : "Couldn't save your setup. Please try again.");
    }
  }

  return (
    <div className="relative flex min-h-dvh flex-col items-center justify-center px-4 py-10">
      <AmbientBackground />
      <motion.div initial={{ opacity: 0, scale: 0.8, rotate: -8 }} animate={{ opacity: 1, scale: 1, rotate: 0 }} transition={{ ...spring.gentle, delay: 0.05 }}>
        <LogoMark className="size-12" />
      </motion.div>

      <ol className="mt-8 flex items-center gap-2" aria-label="Setup progress">
        {STEPS.map((s, i) => (
          <li key={s} className="flex items-center gap-2">
            <motion.span
              className="h-1.5 rounded-full"
              animate={{ width: i === step ? 28 : 10, backgroundColor: i <= step ? "var(--accent)" : "var(--border-strong)" }}
              transition={spring.smooth}
              aria-current={i === step ? "step" : undefined}
            />
            <span className="sr-only">{s}</span>
          </li>
        ))}
      </ol>

      <main id="main" className="glass mt-8 w-full max-w-[520px] overflow-hidden rounded-[var(--radius-xl)]">
        <AnimatePresence mode="wait" custom={dir} initial={false}>
          <motion.section
            key={step}
            custom={dir}
            initial={{ opacity: 0, x: dir * 40 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: dir * -40 }}
            transition={{ duration: 0.35, ease: ease.outExpo }}
            className="p-7 sm:p-8"
          >
            {step === 0 && (
              <>
                <h1 className="text-[24px] font-semibold tracking-tight">Let&apos;s activate your financial OS.</h1>
                <p className="mt-2 text-muted">A few choices and FINORA will be tuned to you. You can change everything later.</p>
                <Field label="What should we call you?" htmlFor="ob-name" className="mt-7">
                  <Input id="ob-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" maxLength={120} autoFocus />
                </Field>
              </>
            )}
            {step === 1 && (
              <>
                <h1 className="text-[24px] font-semibold tracking-tight">Your money, your format.</h1>
                <p className="mt-2 text-muted">Your base currency is used for totals. Foreign-currency wallets are converted with recorded exchange rates.</p>
                <div className="mt-7 space-y-4">
                  <Field label="Base currency" htmlFor="ob-cur"><CurrencySelect id="ob-cur" value={prefs.base_currency} onChange={(v) => patch({ base_currency: v })} /></Field>
                  <Field label="Time zone" htmlFor="ob-tz" hint="Detected from your browser."><TimezoneSelect id="ob-tz" value={prefs.timezone} onChange={(v) => patch({ timezone: v })} /></Field>
                  <Field label="Language & number format" htmlFor="ob-loc">
                    <Select id="ob-loc" value={prefs.locale} onChange={(e) => patch({ locale: e.target.value })}>
                      {LOCALES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
                    </Select>
                  </Field>
                </div>
              </>
            )}
            {step === 2 && (
              <>
                <h1 className="text-[24px] font-semibold tracking-tight">Choose your experience.</h1>
                <p className="mt-2 text-muted">Changes preview instantly.</p>
                <div className="mt-7 space-y-6">
                  <div className="space-y-2"><p className="text-[13px] font-medium text-muted">Theme</p><ThemeControl value={prefs.theme} onChange={(v) => patch({ theme: v })} /></div>
                  <div className="space-y-2"><p className="text-[13px] font-medium text-muted">Motion</p><MotionControl value={prefs.motion_mode} onChange={(v) => patch({ motion_mode: v })} /></div>
                </div>
              </>
            )}
            {step === 3 && (
              <>
                <h1 className="text-[24px] font-semibold tracking-tight">You&apos;re all set{name ? `, ${name.split(" ")[0]}` : ""}.</h1>
                <p className="mt-2 text-muted">Recommended next steps:</p>
                <ul className="mt-6 space-y-3">
                  <li className="flex gap-3 rounded-[var(--radius-md)] bg-bg-sunken/60 p-4">
                    <ShieldCheck className="mt-0.5 size-5 shrink-0 text-accent" />
                    <div><p className="font-medium">Turn on two-factor authentication</p><p className="text-[14px] text-muted">Available now in the Security centre.</p></div>
                  </li>
                  <li className="flex gap-3 rounded-[var(--radius-md)] bg-bg-sunken/60 p-4">
                    <Wallet className="mt-0.5 size-5 shrink-0 text-subtle" />
                    <div><p className="font-medium">Add wallets and opening balances</p><p className="text-[14px] text-muted">Next stop after this: Wallets in the sidebar.</p></div>
                  </li>
                </ul>
              </>
            )}
          </motion.section>
        </AnimatePresence>
        <div className="flex items-center justify-between border-t border-border px-7 py-4 sm:px-8">
          <Button variant="ghost" onClick={() => go(-1)} disabled={step === 0}><ArrowLeft /> Back</Button>
          {step < STEPS.length - 1 ? (
            <Button onClick={() => go(1)}>Continue <ArrowRight /></Button>
          ) : (
            <Button onClick={finish} loading={updatePrefs.isPending || updateProfile.isPending} magnetic><Check /> Enter FINORA</Button>
          )}
        </div>
      </main>
    </div>
  );
}
