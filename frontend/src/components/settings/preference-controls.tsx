"use client";

import { Clapperboard, Gauge, Monitor, Moon, Sun, Zap } from "lucide-react";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { useCurrencies } from "@/hooks/use-security";
import type { Preferences } from "@/lib/types";

export const MOTION_DESCRIPTIONS: Record<Preferences["motion_mode"], string> = {
  cinematic: "Full immersive animation, WebGL visuals and 3D where available.",
  balanced: "Premium transitions tuned for smooth performance. Recommended.",
  minimal: "Lightweight, near-instant transitions focused on productivity.",
};

export function ThemeControl({ value, onChange }: { value: Preferences["theme"]; onChange: (v: Preferences["theme"]) => void }) {
  return (
    <Segmented
      label="Theme"
      value={value}
      onChange={onChange}
      options={[
        { value: "dark", label: "Dark", icon: <Moon /> },
        { value: "light", label: "Light", icon: <Sun /> },
        { value: "system", label: "System", icon: <Monitor /> },
      ]}
    />
  );
}

export function MotionControl({ value, onChange }: { value: Preferences["motion_mode"]; onChange: (v: Preferences["motion_mode"]) => void }) {
  return (
    <div className="space-y-2">
      <Segmented
        label="Motion"
        value={value}
        onChange={onChange}
        options={[
          { value: "cinematic", label: "Cinematic", icon: <Clapperboard /> },
          { value: "balanced", label: "Balanced", icon: <Gauge /> },
          { value: "minimal", label: "Minimal", icon: <Zap /> },
        ]}
      />
      <p className="text-[13px] text-subtle">{MOTION_DESCRIPTIONS[value]} Your system&apos;s reduced-motion setting is always respected.</p>
    </div>
  );
}

export function CurrencySelect({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const { data } = useCurrencies();
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {(data ?? [{ code: value, name: value, symbol: "", exponent: 2 }]).map((c) => (
        <option key={c.code} value={c.code}>{c.code} — {c.name}</option>
      ))}
    </Select>
  );
}

function timeZones(): string[] {
  try {
    return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
  } catch {
    return ["UTC", "Asia/Kolkata", "Asia/Kuwait", "Asia/Dubai", "Europe/London", "America/New_York"];
  }
}

export function TimezoneSelect({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const zones = timeZones();
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {!zones.includes(value) && <option value={value}>{value}</option>}
      {zones.map((z) => <option key={z} value={z}>{z.replaceAll("_", " ")}</option>)}
    </Select>
  );
}

export const LOCALES = [
  { value: "en-IN", label: "English (India)" },
  { value: "en-US", label: "English (US)" },
  { value: "en-GB", label: "English (UK)" },
  { value: "hi-IN", label: "हिन्दी (India)" },
  { value: "kn-IN", label: "ಕನ್ನಡ (India)" },
  { value: "ar-KW", label: "العربية (Kuwait)" },
  { value: "ar-AE", label: "العربية (UAE)" },
];
