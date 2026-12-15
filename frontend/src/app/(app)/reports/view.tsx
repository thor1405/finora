"use client";

import { useState } from "react";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { PageHeader } from "@/components/shell/page-header";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useApi } from "@/hooks/use-api";
import { API_BASE } from "@/lib/api";
import { monthIso, todayIso } from "@/lib/finance";

type Summary = { currency: string; start: string; end: string; income_minor: number; expense_minor: number; net_minor: number; transaction_count: number; unconverted: number;
  categories: { name: string; spend: number; earn: number; count: number }[]; tax_deductible: { name: string; amount_minor: number }[] };

export function ReportsView() {
  const [start, setStart] = useState(`${monthIso()}-01`);
  const [end, setEnd] = useState(todayIso());
  const valid = !!start && !!end;
  const s = useApi<Summary>(valid ? `/reports/summary?start=${start}&end=${end}` : null);
  const q = `start=${start}&end=${end}`;
  const link = (format: string) => `${API_BASE}/reports/export?format=${format}&${q}`;
  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Reports" description="Statements for any period. Exports are generated from your records on demand and aren't stored." />
      <Card spotlight={false} className="mb-4 flex flex-wrap items-end gap-3 p-5">
        <Field label="From" htmlFor="rp-s"><Input id="rp-s" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="To" htmlFor="rp-e"><Input id="rp-e" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <div className="ml-auto flex flex-wrap gap-2">
          {([["pdf", "PDF", FileText], ["xlsx", "Excel", FileSpreadsheet], ["csv", "CSV", Download]] as const).map(([f, l, Icon]) => (
            <a key={f} href={valid ? link(f) : undefined} download className="inline-flex h-9 items-center gap-2 rounded-[var(--radius-md)] border border-border-strong px-3 text-[13px] font-medium hover:bg-accent-soft aria-disabled:opacity-50" aria-disabled={!valid}><Icon className="size-4" /> {l}</a>
          ))}
        </div>
      </Card>
      {s.data && (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-4">
            <StatTile label="Income"><Money minor={s.data.income_minor} currency={s.data.currency} /></StatTile>
            <StatTile label="Spending"><Money minor={s.data.expense_minor} currency={s.data.currency} /></StatTile>
            <StatTile label="Net"><Money minor={s.data.net_minor} currency={s.data.currency} tone="auto" sign /></StatTile>
            <StatTile label="Transactions" hint={s.data.unconverted ? `${s.data.unconverted} without an exchange rate` : undefined}>{s.data.transaction_count}</StatTile>
          </div>
          <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_280px]">
            <Card spotlight={false} className="pb-4">
              <CardHeader title="By category" />
              <table className="mt-3 w-full text-[13.5px]"><thead className="text-muted"><tr><th className="px-6 py-1 text-left font-medium">Category</th><th className="text-right font-medium">Spent</th><th className="text-right font-medium">Earned</th><th className="px-6 text-right font-medium">Count</th></tr></thead>
                <tbody>{s.data.categories.map((c) => <tr key={c.name} className="border-t border-border"><td className="px-6 py-1.5">{c.name}</td><td className="text-right tabular">{c.spend ? <Money minor={c.spend} currency={s.data!.currency} /> : "—"}</td><td className="text-right tabular">{c.earn ? <Money minor={c.earn} currency={s.data!.currency} /> : "—"}</td><td className="px-6 text-right tabular">{c.count}</td></tr>)}</tbody></table>
            </Card>
            <Card spotlight={false} className="h-fit pb-4">
              <CardHeader title="Possibly tax-relevant" description="Categories you marked as tax-deductible. Check with a tax professional." />
              <ul className="mt-3 space-y-1 px-6 text-[13.5px]">{s.data.tax_deductible.length === 0 ? <li className="text-muted">None in this period.</li> : s.data.tax_deductible.map((t) => <li key={t.name} className="flex"><span>{t.name}</span><span className="ml-auto"><Money minor={t.amount_minor} currency={s.data!.currency} /></span></li>)}</ul>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
