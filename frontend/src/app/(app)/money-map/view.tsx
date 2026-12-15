"use client";

import { useState } from "react";
import { ChartCard } from "@/components/charts/charts";
import { PeriodPicker, periodQuery, type PeriodState } from "@/components/finance/period-picker";
import { ErrorState } from "@/components/finance/empty-state";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { useApi, useBaseCurrency } from "@/hooks/use-api";
import { monthIso, todayIso } from "@/lib/finance";

type MoneyMap = { nodes: { name: string; group: string }[]; links: { source: number; target: number; value: number }[] };

export function MoneyMapView() {
  const currency = useBaseCurrency();
  const [period, setPeriod] = useState<PeriodState>({ period: "month", start: `${monthIso()}-01`, end: todayIso() });
  const map = useApi<MoneyMap>(`/insights/money-map?${periodQuery(period)}`);
  return (
    <>
      <PageHeader title="Money map" description="Follow every rupee: income sources → wallets → spending categories and savings." actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      {map.error ? <ErrorState error={map.error} /> : !map.data ? <PageSkeleton /> : (
        <ChartCard chart={{ id: "money_flow", title: "Flow of money", type: "sankey", description: "Band width is proportional to the amount. Switch to the table for exact figures.", data: map.data }} currency={currency} height={460} />
      )}
    </>
  );
}
