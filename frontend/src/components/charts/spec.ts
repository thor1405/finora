/**
 * Turns an analytics payload ({id, type, data}) into a render spec. Keeping this
 * in one place means every chart gets the same marks, colours and table view.
 */

export type Unit = "money" | "pct" | "count";
export type Series = { key: string; label: string };
export type Row = Record<string, string | number | boolean | null | undefined>;

export type ChartPayload = { id: string; title: string; type: string; description: string; data: unknown };

export type Spec =
  | { form: "cartesian"; variant: "bar" | "hbar" | "line" | "area" | "stacked-area"; x: string; xLabel: string; series: Series[]; rows: Row[]; unit: Unit }
  | { form: "donut"; rows: { name: string; value: number }[]; unit: Unit; note?: string }
  | { form: "heatmap"; rows: { weekday: string; hour: string; value: number }[] }
  | { form: "calendar"; rows: { date: string; value: number }[] }
  | { form: "list"; rows: { id: string; date: string; name: string; category: string; value: number }[] }
  | { form: "sankey"; nodes: { name: string; group: string }[]; links: { source: number; target: number; value: number }[] }
  | { form: "treemap"; data: { name: string; children: { name: string; value: number }[] }[] }
  | { form: "waterfall"; rows: { name: string; value: number; total?: boolean }[] }
  | { form: "empty" };

const s = (key: string, label: string): Series => ({ key, label });
const MAX_SLICES = 7;

function foldOther(rows: { name: string; value: number }[]) {
  const pos = rows.filter((r) => r.value > 0);
  if (pos.length <= MAX_SLICES + 1) return pos;
  const head = pos.slice(0, MAX_SLICES);
  const rest = pos.slice(MAX_SLICES).reduce((a, r) => a + r.value, 0);
  return [...head, { name: "Other", value: rest }];
}

function pretty(name: string) {
  return name.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function toSpec(chart: ChartPayload): Spec {
  const d = chart.data as never;
  const arr = Array.isArray(d) ? (d as Row[]) : [];
  const cart = (variant: "bar" | "hbar" | "line" | "area" | "stacked-area", x: string, xLabel: string, series: Series[], rows: Row[] = arr, unit: Unit = "money"): Spec =>
    rows.length ? { form: "cartesian", variant, x, xLabel, series, rows, unit } : { form: "empty" };
  const donut = (rows: { name: string; value: number }[], note?: string): Spec =>
    rows.some((r) => r.value > 0) ? { form: "donut", rows: foldOther(rows.map((r) => ({ ...r, name: pretty(r.name) }))), unit: "money", note } : { form: "empty" };

  switch (chart.id) {
    case "spending_by_category": case "payment_methods": case "recurring_vs_oneoff": case "income_sources": case "source_breakdown":
      return donut(arr as never);
    case "needs_wants_savings": {
      const v = d as { income: number; groups: { name: string; value: number; target_pct: number }[] };
      return donut(v.groups, v.income ? `Guideline: needs 50%, wants 30%, savings 20% of income.` : "No income recorded this period.");
    }
    case "subcategory_treemap":
      return arr.length ? { form: "treemap", data: d } : { form: "empty" };
    case "income_vs_expense": return cart("bar", "month", "Month", [s("income", "Income"), s("expense", "Spending")]);
    case "daily_spending": return cart("line", "date", "Date", [s("value", "Spent"), s("avg7", "7-day average")]);
    case "cumulative_spending": return cart("line", "day", "Day of period", [s("current", "This period"), s("previous", "Last period")]);
    case "category_trend": {
      const v = d as { series: string[]; rows: Row[] };
      return cart("stacked-area", "month", "Month", v.series.map((n) => s(n, n)), v.rows);
    }
    case "weekday_hour_heatmap": return arr.length ? { form: "heatmap", rows: d } : { form: "empty" };
    case "calendar_heatmap": return arr.some((r) => Number(r.value) > 0) ? { form: "calendar", rows: d } : { form: "empty" };
    case "top_merchants": case "tag_breakdown": case "debt_overview": return cart("hbar", "name", "Name", [s("value", chart.id === "debt_overview" ? "Balance" : "Spent")]);
    case "wallet_balances": return cart("bar", "name", "Wallet", [s("value", "Balance")]);
    case "net_worth_trend": return cart("area", "month", "Month", [s("value", "Net worth")]);
    case "savings_rate_trend": return cart("line", "month", "Month", [s("rate", "Savings rate")], arr, "pct");
    case "budget_vs_actual": return cart("bar", "name", "Budget", [s("limit", "Limit"), s("spent", "Spent")]);
    case "transaction_size_distribution":
      return cart("bar", "bucket", "Size", [s("count", "Expenses")], arr.map((r) => ({ ...r, bucket: `${r.from}|${r.to}` })), "count");
    case "largest_transactions": return arr.length ? { form: "list", rows: d } : { form: "empty" };
    case "cash_flow_waterfall": return arr.length > 1 || (arr[0] && Number(arr[0].value) > 0) ? { form: "waterfall", rows: d } : { form: "empty" };
    case "time_of_day": case "weekday_spending": return cart("bar", "name", "When", [s("value", chart.id === "weekday_spending" ? "Average per day" : "Spent")]);
    case "day_of_month": return cart("bar", "day", "Day", [s("value", "Spent")]);
    case "mood_spending": {
      const v = d as { moods: Row[] };
      return v.moods.length ? cart("bar", "name", "Mood", [s("value", "Spent")], v.moods.map((m) => ({ ...m, name: pretty(String(m.name)) }))) : { form: "empty" };
    }
    case "average_transaction_trend": return cart("line", "month", "Month", [s("mean", "Mean"), s("median", "Median")]);
    case "category_comparison": return cart("bar", "name", "Category", [s("previous", "Last period"), s("current", "This period")], arr.slice(0, 8));
    case "money_flow": {
      const v = d as { nodes: { name: string; group: string }[]; links: { source: number; target: number; value: number }[] };
      return v.links?.length ? { form: "sankey", nodes: v.nodes, links: v.links } : { form: "empty" };
    }
    case "spending_velocity": return cart("line", "date", "Date", [s("actual", "Spent so far"), s("even_pace", "Even pace")]);
    default: return { form: "empty" };
  }
}

/** Columns + rows for the accessible table view of any spec. */
export function toTable(spec: Spec): { columns: { key: string; label: string; unit?: Unit | "text" }[]; rows: Row[] } {
  switch (spec.form) {
    case "cartesian":
      return { columns: [{ key: spec.x, label: spec.xLabel, unit: "text" }, ...spec.series.map((x) => ({ ...x, unit: spec.unit }))], rows: spec.rows };
    case "donut": {
      const total = spec.rows.reduce((a, r) => a + r.value, 0) || 1;
      return { columns: [{ key: "name", label: "Name", unit: "text" }, { key: "value", label: "Amount", unit: "money" }, { key: "share", label: "Share", unit: "pct" }],
        rows: spec.rows.map((r) => ({ ...r, share: Math.round((r.value / total) * 1000) / 10 })) };
    }
    case "heatmap": return { columns: [{ key: "weekday", label: "Weekday", unit: "text" }, { key: "hour", label: "Hour", unit: "text" }, { key: "value", label: "Spent", unit: "money" }], rows: spec.rows };
    case "calendar": return { columns: [{ key: "date", label: "Date", unit: "text" }, { key: "value", label: "Spent", unit: "money" }], rows: spec.rows.filter((r) => r.value > 0) };
    case "list": return { columns: [{ key: "date", label: "Date", unit: "text" }, { key: "name", label: "Description", unit: "text" }, { key: "category", label: "Category", unit: "text" }, { key: "value", label: "Amount", unit: "money" }], rows: spec.rows };
    case "sankey": return { columns: [{ key: "from", label: "From", unit: "text" }, { key: "to", label: "To", unit: "text" }, { key: "value", label: "Amount", unit: "money" }],
      rows: spec.links.map((l) => ({ from: spec.nodes[l.source]?.name, to: spec.nodes[l.target]?.name, value: l.value })) };
    case "treemap": return { columns: [{ key: "parent", label: "Category", unit: "text" }, { key: "name", label: "Subcategory", unit: "text" }, { key: "value", label: "Spent", unit: "money" }],
      rows: spec.data.flatMap((p) => p.children.map((c) => ({ parent: p.name, name: c.name, value: c.value }))) };
    case "waterfall": return { columns: [{ key: "name", label: "Step", unit: "text" }, { key: "value", label: "Amount", unit: "money" }], rows: spec.rows };
    default: return { columns: [], rows: [] };
  }
}
