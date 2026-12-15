"use client";

import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";

export type PeriodState = { period: string; start: string; end: string };
export const PERIODS = [["week", "This week"], ["month", "This month"], ["last_30", "Last 30 days"], ["quarter", "This quarter"], ["year", "This year"], ["last_12_months", "Last 12 months"], ["custom", "Custom…"]] as const;

export function periodQuery(p: PeriodState): string {
  const q = new URLSearchParams({ period: p.period });
  if (p.period === "custom") { q.set("start", p.start); q.set("end", p.end); }
  return q.toString();
}

export function PeriodPicker({ value, onChange }: { value: PeriodState; onChange: (v: PeriodState) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select aria-label="Period" value={value.period} onChange={(e) => onChange({ ...value, period: e.target.value })} className="w-44">
        {PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </Select>
      {value.period === "custom" && (
        <>
          <Input aria-label="Start date" type="date" value={value.start} onChange={(e) => onChange({ ...value, start: e.target.value })} className="w-40" />
          <Input aria-label="End date" type="date" value={value.end} onChange={(e) => onChange({ ...value, end: e.target.value })} className="w-40" />
        </>
      )}
    </div>
  );
}
