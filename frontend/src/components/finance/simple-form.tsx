"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { parseMoneyInput } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

/**
 * Small declarative form for the many "create X" dialogs. Money fields are
 * parsed to minor units with string arithmetic (no floats).
 */
export type FieldSpec =
  | { name: string; label: string; type: "text" | "date" | "url"; required?: boolean; placeholder?: string; hint?: string; initial?: string; maxLength?: number }
  | { name: string; label: string; type: "money"; required?: boolean; hint?: string; initial?: string }
  | { name: string; label: string; type: "number"; required?: boolean; min?: number; max?: number; step?: number; hint?: string; initial?: string }
  | { name: string; label: string; type: "select"; options: readonly (readonly [string, string])[]; required?: boolean; hint?: string; initial?: string }
  | { name: string; label: string; type: "checkbox"; initial?: string; hint?: string };

export function SimpleFormModal({ open, onOpenChange, title, description, fields, currency, submitLabel = "Save", onSubmit, busy, children }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: string; description?: ReactNode; fields: FieldSpec[]; currency: string;
  submitLabel?: string; onSubmit: (values: Record<string, string | number | boolean | null>) => void; busy?: boolean; children?: ReactNode;
}) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={title} description={description} wide={fields.length > 6}>
      {open && <Body fields={fields} currency={currency} submitLabel={submitLabel} onSubmit={onSubmit} busy={busy} cancel={() => onOpenChange(false)}>{children}</Body>}
    </Modal>
  );
}

function Body({ fields, currency, submitLabel, onSubmit, busy, cancel, children }: { fields: FieldSpec[]; currency: string; submitLabel: string; onSubmit: (v: Record<string, string | number | boolean | null>) => void; busy?: boolean; cancel: () => void; children?: ReactNode }) {
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.name, f.initial ?? (f.type === "select" ? f.options[0]?.[0] ?? "" : "")])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  function submit(e: FormEvent) {
    e.preventDefault();
    const out: Record<string, string | number | boolean | null> = {};
    const errs: Record<string, string> = {};
    for (const f of fields) {
      const raw = (values[f.name] ?? "").trim();
      if (f.type === "checkbox") { out[f.name] = raw === "1"; continue; }
      if (!raw) { if ("required" in f && f.required) errs[f.name] = "Required"; else out[f.name] = null; continue; }
      if (f.type === "money") {
        const m = parseMoneyInput(raw, CURRENCY_EXPONENTS[currency] ?? 2);
        if (m === null) errs[f.name] = "Enter an amount like 1500 or 1500.50"; else out[f.name] = m;
      } else if (f.type === "number") {
        const n = Number(raw);
        if (!Number.isFinite(n) || (f.min !== undefined && n < f.min) || (f.max !== undefined && n > f.max)) errs[f.name] = `Enter a number${f.min !== undefined ? ` from ${f.min}` : ""}${f.max !== undefined ? ` to ${f.max}` : ""}`;
        else out[f.name] = n;
      } else out[f.name] = raw;
    }
    setErrors(errs);
    if (!Object.keys(errs).length) onSubmit(out);
  }
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <div className={fields.length > 3 ? "grid gap-3 sm:grid-cols-2" : "space-y-3"}>
        {fields.map((f, i) => {
          const id = `sf-${f.name}`;
          const set = (v: string) => setValues((o) => ({ ...o, [f.name]: v }));
          if (f.type === "checkbox") return (
            <label key={f.name} className="flex items-center gap-2 self-end pb-3 text-[14px] text-muted"><input type="checkbox" checked={values[f.name] === "1"} onChange={(e) => set(e.target.checked ? "1" : "")} className="size-4 accent-[var(--accent)]" />{f.label}</label>
          );
          return (
            <Field key={f.name} label={f.type === "money" ? `${f.label} (${currency})` : f.label} htmlFor={id} error={errors[f.name]} hint={f.hint}>
              {f.type === "select" ? (
                <Select id={id} value={values[f.name]} onChange={(e) => set(e.target.value)}>{f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
              ) : (
                <Input id={id} autoFocus={i === 0} value={values[f.name]} onChange={(e) => set(e.target.value)} invalid={!!errors[f.name]}
                  type={f.type === "money" ? "text" : f.type} inputMode={f.type === "money" ? "decimal" : undefined}
                  {...(f.type === "number" ? { min: f.min, max: f.max, step: f.step ?? "any" } : {})}
                  {...("placeholder" in f ? { placeholder: f.placeholder } : {})} {...("maxLength" in f ? { maxLength: f.maxLength } : {})} />
              )}
            </Field>
          );
        })}
      </div>
      {children}
      <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={cancel}>Cancel</Button><Button type="submit" loading={busy}>{submitLabel}</Button></div>
    </form>
  );
}
