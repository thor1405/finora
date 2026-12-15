"use client";

import { useState } from "react";
import { toast } from "sonner";
import { CurrencySelect, LOCALES, MotionControl, ThemeControl, TimezoneSelect } from "@/components/settings/preference-controls";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useUpdateProfile } from "@/hooks/use-security";
import { useSession, useUpdatePreferences } from "@/hooks/use-session";
import { ApiError } from "@/lib/api";
import type { Preferences } from "@/lib/types";

export function SettingsView() {
  const { data: user } = useSession();
  const update = useUpdatePreferences();
  if (!user?.preferences) return <PageSkeleton />;
  const prefs = user.preferences;

  const save = (patch: Partial<Preferences>, message = "Preferences saved") =>
    update.mutate(patch, {
      onSuccess: () => toast.success(message),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : "Couldn't save preferences"),
    });

  return (
    <div className="max-w-3xl">
      <PageHeader title="Settings" description="Personalise how FINORA looks, moves and handles your data." />
      <div className="space-y-4">
        <ProfileCard key={user.full_name ?? ""} email={user.email} fullName={user.full_name} />

        <Card spotlight={false} className="pb-6">
          <CardHeader title="Regional" description="Used for formatting and as the default currency for new wallets." />
          <div className="mt-5 grid gap-4 px-6 sm:grid-cols-3">
            <Field label="Base currency" htmlFor="currency">
              <CurrencySelect id="currency" value={prefs.base_currency} onChange={(v) => save({ base_currency: v })} />
            </Field>
            <Field label="Time zone" htmlFor="tz">
              <TimezoneSelect id="tz" value={prefs.timezone} onChange={(v) => save({ timezone: v })} />
            </Field>
            <Field label="Language & format" htmlFor="locale">
              <Select id="locale" value={prefs.locale} onChange={(e) => save({ locale: e.target.value })}>
                {LOCALES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
              </Select>
            </Field>
          </div>
        </Card>

        <Card spotlight={false} className="pb-6">
          <CardHeader title="Appearance & motion" />
          <div className="mt-5 space-y-5 px-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-[14px]">Theme</span>
              <ThemeControl value={prefs.theme} onChange={(v) => save({ theme: v }, "Theme updated")} />
            </div>
            <div className="space-y-2">
              <span className="text-[14px]">Animation</span>
              <MotionControl value={prefs.motion_mode} onChange={(v) => save({ motion_mode: v }, "Motion preference updated")} />
            </div>
          </div>
        </Card>

        <Card spotlight={false} className="pb-6">
          <CardHeader title="AI & privacy" />
          <div className="mt-5 flex items-start justify-between gap-6 px-6">
            <div>
              <label htmlFor="ai-consent" className="text-[14px] font-medium">Allow external AI processing</label>
              <p className="mt-1 max-w-lg text-[13px] text-muted">
                When off (default), FINORA only uses local processing. When on, the minimum necessary data may be sent to the AI
                provider configured by your administrator for features such as the copilot. Financial calculations always run on
                FINORA&apos;s own servers.
              </p>
            </div>
            <Switch
              id="ai-consent"
              checked={prefs.ai_external_processing_consent}
              onCheckedChange={(v) => save({ ai_external_processing_consent: v }, v ? "External AI processing allowed" : "External AI processing disabled")}
            />
          </div>
        </Card>

        <Card spotlight={false} className="pb-6">
          <CardHeader title="Planning assumptions" description="Used by the health score, forecasts and the freedom countdown." />
          <div className="mt-5 grid gap-4 px-6 sm:grid-cols-2">
            <Field label="Emergency fund target (months of spending)" htmlFor="ef-months">
              <Select id="ef-months" value={String(prefs.emergency_fund_months ?? 6)} onChange={(e) => save({ emergency_fund_months: Number(e.target.value) }, "Emergency fund target saved")}>
                {[3, 4, 6, 9, 12].map((n) => <option key={n} value={n}>{n} months</option>)}
              </Select>
            </Field>
            <Field label="Financial independence multiple" htmlFor="fi-mult" hint="Times your yearly spending. 25× matches a 4% withdrawal rate.">
              <Select id="fi-mult" value={String(prefs.fi_multiple ?? 25)} onChange={(e) => save({ fi_multiple: Number(e.target.value) }, "Independence multiple saved")}>
                {[20, 25, 30, 33, 40].map((n) => <option key={n} value={n}>{n}×</option>)}
              </Select>
            </Field>
          </div>
          <div className="mt-5 flex items-start justify-between gap-6 px-6">
            <div>
              <label htmlFor="autopilot" className="text-[14px] font-medium">Autopilot</label>
              <p className="mt-1 max-w-lg text-[13px] text-muted">Runs FINORA&apos;s agents daily to create reminders and suggestions. It never moves money. Fine-tune it on the Agents page.</p>
            </div>
            <Switch id="autopilot" checked={!!prefs.autopilot?.enabled}
              onCheckedChange={(v) => prefs.autopilot && save({ autopilot: { ...prefs.autopilot, enabled: v } }, v ? "Autopilot on" : "Autopilot off")} />
          </div>
        </Card>
      </div>
    </div>
  );
}

function ProfileCard({ email, fullName }: { email: string; fullName: string | null }) {
  const profile = useUpdateProfile();
  const [name, setName] = useState(fullName ?? "");
  return (
    <Card spotlight={false} className="pb-6">
      <CardHeader title="Profile" />
      <form
        className="mt-5 flex flex-col gap-3 px-6 sm:flex-row sm:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          profile.mutate({ full_name: name.trim() || null }, { onSuccess: () => toast.success("Profile updated") });
        }}
      >
        <Field label="Display name" htmlFor="name" className="flex-1">
          <Input id="name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} autoComplete="name" />
        </Field>
        <Button type="submit" loading={profile.isPending} disabled={name === (fullName ?? "")}>Save</Button>
      </form>
      <p className="mt-3 px-6 text-[13px] text-subtle">Signed in as {email}. Your name is encrypted at rest.</p>
    </Card>
  );
}
