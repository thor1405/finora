"use client";

import { useState } from "react";
import { BarChart3 } from "lucide-react";
import { ChartCard } from "@/components/charts/charts";
import type { ChartPayload } from "@/components/charts/spec";
import { EmptyState, ErrorState, StatTile } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { PeriodPicker, periodQuery, type PeriodState } from "@/components/finance/period-picker";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Select } from "@/components/ui/select";
import { useApi, useWallets } from "@/hooks/use-api";
import { monthIso, todayIso } from "@/lib/finance";

type Overview = { currency: string; income_minor: number; expense_minor: number; net_minor: number; expense_change_pct: number | null; savings_rate_pct: number | null; transaction_count: number; unconverted_count: number };
type Catalog = { id: string; title: string; type: string; description: string }[];

const GROUPS: [string, string[]][] = [
  ["Where it goes", ["spending_by_category", "subcategory_treemap", "top_merchants", "needs_wants_savings", "cash_flow_waterfall", "money_flow", "largest_transactions", "category_comparison", "tag_breakdown"]],
  ["Over time", ["income_vs_expense", "daily_spending", "cumulative_spending", "spending_velocity", "category_trend", "net_worth_trend", "savings_rate_trend", "average_transaction_trend", "calendar_heatmap"]],
  ["Habits", ["weekday_hour_heatmap", "time_of_day", "weekday_spending", "day_of_month", "transaction_size_distribution", "payment_methods", "recurring_vs_oneoff", "mood_spending", "source_breakdown"]],
  ["Accounts & plans", ["wallet_balances", "budget_vs_actual", "debt_overview", "income_sources"]],
];
const WIDE = new Set(["money_flow", "calendar_heatmap", "weekday_hour_heatmap", "category_trend", "income_vs_expense", "subcategory_treemap"]);

export function AnalyticsView() {
  const [period, setPeriod] = useState<PeriodState>({ period: "month", start: `${monthIso()}-01`, end: todayIso() });
  const [group, setGroup] = useState(GROUPS[0][0]);
  const [walletId, setWalletId] = useState("");
  const catalog = useApi<Catalog>("/analytics/catalog", { staleTime: Infinity });
  const { data: wallets } = useWallets();
  const ids = (GROUPS.find((g) => g[0] === group)?.[1] ?? []).join(",");
  const q = `/analytics?charts=${ids}&${periodQuery(period)}${walletId ? `&wallet_id=${walletId}` : ""}`;
  const data = useApi<{ overview: Overview; charts: ChartPayload[] }>(period.period === "custom" && !(period.start && period.end) ? null : q);

  if (!catalog.data) return <PageSkeleton />;
  const o = data.data?.overview;
  return (
    <>
      <PageHeader title="Analytics" description={`${catalog.data.length} interactive charts, all computed from your own records. Every chart has a table view.`} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <PeriodPicker value={period} onChange={setPeriod} />
        <Select aria-label="Wallet" value={walletId} onChange={(e) => setWalletId(e.target.value)} className="w-44">
          <option value="">All wallets</option>{wallets?.wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </Select>
      </div>
      {o && (
        <div className="mb-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile label="Income"><Money minor={o.income_minor} currency={o.currency} /></StatTile>
          <StatTile label="Spending" hint={o.expense_change_pct !== null ? `${o.expense_change_pct > 0 ? "+" : ""}${o.expense_change_pct}% vs previous period` : "No previous period to compare"}><Money minor={o.expense_minor} currency={o.currency} /></StatTile>
          <StatTile label="Net"><Money minor={o.net_minor} currency={o.currency} tone="auto" sign /></StatTile>
          <StatTile label="Savings rate" hint={`${o.transaction_count} transactions${o.unconverted_count ? ` · ${o.unconverted_count} not converted` : ""}`}>{o.savings_rate_pct === null ? "—" : `${o.savings_rate_pct}%`}</StatTile>
        </div>
      )}
      <div role="tablist" aria-label="Chart groups" className="mb-4 flex flex-wrap gap-1">
        {GROUPS.map(([name]) => (
          <button key={name} role="tab" aria-selected={group === name} onClick={() => setGroup(name)}
            className={`rounded-full px-3.5 py-1.5 text-[13px] font-medium transition-colors ${group === name ? "bg-accent text-accent-fg" : "bg-bg-sunken text-muted hover:text-fg"}`}>{name}</button>
        ))}
      </div>
      {data.error ? <ErrorState error={data.error} retry={() => data.refetch()} /> : !data.data ? <PageSkeleton /> : o && o.transaction_count === 0 && group !== "Accounts & plans" ? (
        <div className="glass rounded-[var(--radius-xl)]"><EmptyState icon={BarChart3} title="No transactions in this period" body="Charts appear as soon as there's real data — FINORA never fills them with sample numbers." /></div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.data.charts.map((c) => <ChartCard key={c.id} chart={c} currency={o?.currency ?? "INR"} className={WIDE.has(c.id) ? "lg:col-span-2" : undefined} />)}
        </div>
      )}
    </>
  );
}
