"use client";

import { useState, type ReactNode } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Sankey, Tooltip, Treemap, XAxis, YAxis,
} from "recharts";
import { BarChart3, Table2 } from "lucide-react";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { toSpec, toTable, type ChartPayload, type Row, type Spec, type Unit } from "./spec";

/** Categorical slots in fixed order (validated palette in globals.css). Never cycled. */
export const SERIES = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`);
const OTHER = "var(--chart-other)";
const AXIS = { fill: "var(--chart-axis)", fontSize: 12 };

export function fmt(value: unknown, unit: Unit | "text" | undefined, currency: string, compact = false): string {
  if (value === null || value === undefined || value === "") return "—";
  if (unit === "money") return formatMoney(Number(value), currency, { compact });
  if (unit === "pct") return `${value}%`;
  if (unit === "count") return Number(value).toLocaleString();
  return String(value);
}

function xTick(value: unknown): string {
  const v = String(value);
  if (/^\d{4}-\d{2}$/.test(v)) return new Date(`${v}-01T00:00`).toLocaleDateString(undefined, { month: "short" });
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) return new Date(`${v}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return v.length > 14 ? `${v.slice(0, 13)}…` : v;
}

type TipItem = { name?: unknown; value?: unknown; color?: string; dataKey?: unknown; payload?: Row };
function Tip({ active, payload, label, unit, currency, labelFormat }: { active?: boolean; payload?: readonly TipItem[]; label?: unknown; unit: Unit; currency: string; labelFormat?: (l: unknown) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass-strong rounded-[var(--radius-md)] px-3 py-2 text-[12.5px] shadow-lg">
      {label !== undefined && <p className="mb-1 font-medium text-fg">{labelFormat ? labelFormat(label) : String(label)}</p>}
      {payload.map((p, i) => (
        <p key={i} className="flex items-center gap-2 text-muted">
          <span className="size-2 rounded-full" style={{ background: p.color }} />
          <span>{String(p.name ?? "")}</span>
          <span className="ml-auto pl-3 font-medium text-fg tabular">{fmt(p.value, unit, currency)}</span>
        </p>
      ))}
    </div>
  );
}

function Legend({ items }: { items: { label: string; color: string }[] }) {
  if (items.length < 2) return null;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12.5px] text-muted" aria-label="Legend">
      {items.map((it) => (
        <li key={it.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-[3px]" style={{ background: it.color }} />{it.label}</li>
      ))}
    </ul>
  );
}

function Cartesian({ spec, currency, height }: { spec: Extract<Spec, { form: "cartesian" }>; currency: string; height: number }) {
  const { variant, x, series, rows, unit } = spec;
  const colors = series.map((sr, i) => (sr.key === "Other" ? OTHER : SERIES[i] ?? OTHER));
  const label = (l: unknown) => (x === "bucket" ? String(l).split("|").map((v) => formatMoney(Number(v), currency, { compact: true })).join(" – ") : xTick(l));
  const yFmt = (v: number) => fmt(v, unit, currency, true);
  const tip = <Tooltip cursor={{ fill: "var(--chart-grid)", stroke: "var(--chart-axis)", strokeWidth: 1 }} content={(p) => <Tip {...(p as object)} unit={unit} currency={currency} labelFormat={label} />} />;
  const grid = <CartesianGrid stroke="var(--chart-grid)" vertical={false} />;
  const common = { data: rows, margin: { top: 8, right: 8, left: 0, bottom: 0 } };
  const xAxis = <XAxis dataKey={x} tick={AXIS} tickLine={false} axisLine={{ stroke: "var(--chart-grid)" }} tickFormatter={label} minTickGap={16} />;
  const yAxis = <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={yFmt} />;

  let chart: ReactNode;
  if (variant === "hbar") {
    chart = (
      <BarChart {...common} layout="vertical" margin={{ top: 0, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--chart-grid)" horizontal={false} />
        <XAxis type="number" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={yFmt} />
        <YAxis type="category" dataKey={x} tick={AXIS} tickLine={false} axisLine={false} width={120} tickFormatter={xTick} interval={0} />
        {tip}
        {series.map((sr, i) => <Bar key={sr.key} dataKey={sr.key} name={sr.label} fill={colors[i]} radius={[0, 4, 4, 0]} maxBarSize={18} />)}
      </BarChart>
    );
  } else if (variant === "bar") {
    chart = (
      <BarChart {...common} barGap={2}>
        {grid}{xAxis}{yAxis}{tip}
        {series.map((sr, i) => <Bar key={sr.key} dataKey={sr.key} name={sr.label} fill={colors[i]} radius={[4, 4, 0, 0]} maxBarSize={28} />)}
      </BarChart>
    );
  } else if (variant === "line") {
    chart = (
      <LineChart {...common}>
        {grid}{xAxis}{yAxis}{tip}
        {series.map((sr, i) => (
          <Line key={sr.key} dataKey={sr.key} name={sr.label} stroke={colors[i]} strokeWidth={2} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--bg-elevated)" }}
            strokeDasharray={i === 1 ? "5 4" : undefined} connectNulls={false} type="monotone" />
        ))}
      </LineChart>
    );
  } else {
    const stacked = variant === "stacked-area";
    chart = (
      <AreaChart {...common}>
        {grid}{xAxis}{yAxis}{tip}
        {series.map((sr, i) => (
          <Area key={sr.key} dataKey={sr.key} name={sr.label} stroke={colors[i]} fill={colors[i]} fillOpacity={stacked ? 0.55 : 0.16} strokeWidth={stacked ? 1.5 : 2}
            stackId={stacked ? "a" : undefined} type="monotone" />
        ))}
      </AreaChart>
    );
  }
  return (
    <div className="space-y-3">
      <Legend items={series.map((sr, i) => ({ label: sr.label, color: colors[i] }))} />
      <div style={{ height: variant === "hbar" ? Math.min(height, rows.length * 26 + 36) : height }}><ResponsiveContainer width="100%" height="100%">{chart as React.ReactElement}</ResponsiveContainer></div>
    </div>
  );
}

function Donut({ spec, currency, height }: { spec: Extract<Spec, { form: "donut" }>; currency: string; height: number }) {
  const total = spec.rows.reduce((a, r) => a + r.value, 0);
  const colors = spec.rows.map((r, i) => (r.name === "Other" ? OTHER : SERIES[i]));
  return (
    <div className="grid items-center gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="relative" style={{ height: Math.min(height, 220) }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={spec.rows} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={1.5} stroke="var(--bg-elevated)" strokeWidth={2} cornerRadius={4}>
              {spec.rows.map((r, i) => <Cell key={r.name} fill={colors[i]} />)}
            </Pie>
            <Tooltip content={(p) => <Tip {...(p as object)} unit="money" currency={currency} />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div><p className="text-[11px] text-subtle">Total</p><p className="text-[15px] font-semibold tabular">{formatMoney(total, currency, { compact: true })}</p></div>
        </div>
      </div>
      <ul className="space-y-1.5 text-[13px]">
        {spec.rows.map((r, i) => (
          <li key={r.name} className="flex items-center gap-2">
            <span className="size-2.5 shrink-0 rounded-[3px]" style={{ background: colors[i] }} />
            <span className="truncate text-muted">{r.name}</span>
            <span className="ml-auto tabular text-fg">{formatMoney(r.value, currency, { compact: true })}</span>
            <span className="w-11 text-right tabular text-subtle">{total ? Math.round((r.value / total) * 100) : 0}%</span>
          </li>
        ))}
        {spec.note && <li className="pt-1 text-[12px] text-subtle">{spec.note}</li>}
      </ul>
    </div>
  );
}

function seqColor(value: number, max: number) {
  if (value <= 0 || max <= 0) return "var(--chart-grid)";
  const step = Math.min(7, Math.max(1, Math.ceil((value / max) * 7)));
  return `var(--seq-${step})`;
}

function Heatmap({ spec, currency }: { spec: Extract<Spec, { form: "heatmap" }>; currency: string }) {
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const hours = [...Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0")), "any"];
  const map = new Map(spec.rows.map((r) => [`${r.weekday}|${r.hour}`, r.value]));
  const max = Math.max(...spec.rows.map((r) => r.value));
  return (
    <div className="overflow-x-auto">
      <div className="grid min-w-[560px] gap-[2px]" style={{ gridTemplateColumns: `36px repeat(${hours.length}, minmax(0,1fr))` }}>
        <span />
        {hours.map((h) => <span key={h} className="text-center text-[10px] text-subtle">{h === "any" ? "?" : Number(h) % 3 === 0 ? h : ""}</span>)}
        {days.map((d) => (
          <div key={d} className="contents">
            <span className="text-[11px] leading-[18px] text-subtle">{d}</span>
            {hours.map((h) => {
              const v = map.get(`${d}|${h}`) ?? 0;
              return <span key={h} title={`${d} ${h === "any" ? "no time recorded" : `${h}:00`}: ${formatMoney(v, currency)}`} className="h-[18px] rounded-[3px]" style={{ background: seqColor(v, max) }} />;
            })}
          </div>
        ))}
      </div>
      <p className="mt-2 text-[11.5px] text-subtle">&ldquo;?&rdquo; = transactions logged without a time. Darker = more spent.</p>
    </div>
  );
}

function Calendar({ spec, currency }: { spec: Extract<Spec, { form: "calendar" }>; currency: string }) {
  const max = Math.max(...spec.rows.map((r) => r.value));
  const first = new Date(`${spec.rows[0].date}T00:00`);
  const pad = (first.getDay() + 6) % 7;
  const cells: ({ date: string; value: number } | null)[] = [...Array(pad).fill(null), ...spec.rows];
  return (
    <div className="overflow-x-auto pb-1">
      <div className="grid w-max grid-flow-col grid-rows-7 gap-[3px]">
        {cells.map((c, i) => c ? <span key={c.date} title={`${c.date}: ${formatMoney(c.value, currency)}`} className="size-[11px] rounded-[2px]" style={{ background: seqColor(c.value, max) }} /> : <span key={`p${i}`} className="size-[11px]" />)}
      </div>
      <div className="mt-2 flex items-center gap-1 text-[11px] text-subtle">Less {[1, 3, 5, 7].map((n) => <span key={n} className="size-[10px] rounded-[2px]" style={{ background: `var(--seq-${n})` }} />)} More</div>
    </div>
  );
}

function List({ spec, currency }: { spec: Extract<Spec, { form: "list" }>; currency: string }) {
  const max = Math.max(...spec.rows.map((r) => r.value));
  return (
    <ol className="space-y-2">
      {spec.rows.map((r) => (
        <li key={r.id} className="text-[13px]">
          <div className="flex items-baseline gap-2"><span className="truncate font-medium">{r.name}</span><span className="text-subtle">{r.category}</span><span className="ml-auto tabular">{formatMoney(r.value, currency)}</span></div>
          <div className="mt-1 h-1.5 rounded-full bg-[var(--chart-grid)]"><div className="h-full rounded-full" style={{ width: `${(r.value / max) * 100}%`, background: SERIES[0] }} /></div>
        </li>
      ))}
    </ol>
  );
}

function waterfallRows(input: { name: string; value: number; total?: boolean }[]) {
  const out: { name: string; base: number; bar: number; raw: number; kind: string }[] = [];
  let run = 0;
  for (const r of input) {
    if (r.total) { out.push({ name: r.name, base: Math.min(0, r.value), bar: Math.abs(r.value), raw: r.value, kind: "total" }); continue; }
    const start = run;
    run += r.value;
    out.push({ name: r.name, base: Math.min(start, run), bar: Math.abs(r.value), raw: r.value, kind: r.value >= 0 ? "in" : "out" });
  }
  return out;
}

function Waterfall({ spec, currency, height }: { spec: Extract<Spec, { form: "waterfall" }>; currency: string; height: number }) {
  const rows = waterfallRows(spec.rows);
  const color = { in: SERIES[0], out: SERIES[1], total: SERIES[2] } as Record<string, string>;
  return (
    <div className="space-y-3">
      <Legend items={[{ label: "Money in", color: SERIES[0] }, { label: "Money out", color: SERIES[1] }, { label: "Left over", color: SERIES[2] }]} />
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
            <XAxis dataKey="name" tick={{ ...AXIS, fontSize: 11 }} tickLine={false} axisLine={{ stroke: "var(--chart-grid)" }} tickFormatter={(v: string) => (v.length > 9 ? `${v.slice(0, 8)}…` : v)} interval={0} angle={-30} textAnchor="end" height={54} />
            <YAxis tick={AXIS} tickLine={false} axisLine={false} width={64} tickFormatter={(v: number) => formatMoney(v, currency, { compact: true })} />
            <Tooltip cursor={{ fill: "var(--chart-grid)" }} content={(p) => {
              const row = (p as unknown as { payload?: readonly { payload: { name: string; raw: number } }[] }).payload?.[0]?.payload;
              return row ? <div className="glass-strong rounded-[var(--radius-md)] px-3 py-2 text-[12.5px] shadow-lg"><p className="font-medium">{row.name}</p><p className="tabular text-muted">{formatMoney(row.raw, currency, { signDisplay: "exceptZero" })}</p></div> : null;
            }} />
            <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
            <Bar dataKey="bar" stackId="w" radius={[4, 4, 4, 4]} maxBarSize={36}>{rows.map((r) => <Cell key={r.name} fill={color[r.kind]} />)}</Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function SankeyView({ spec, currency, height }: { spec: Extract<Spec, { form: "sankey" }>; currency: string; height: number }) {
  const groups = ["income", "pool", "expense", "savings"];
  const colorFor = (g: string) => SERIES[Math.max(0, groups.indexOf(g))] ?? OTHER;
  return (
    <div className="space-y-3">
      <Legend items={[{ label: "Income", color: SERIES[0] }, { label: "Wallets", color: SERIES[1] }, { label: "Spending", color: SERIES[2] }, { label: "Savings", color: SERIES[3] }]} />
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <Sankey data={{ nodes: spec.nodes, links: spec.links }} nodePadding={18} nodeWidth={10} margin={{ top: 8, right: 170, bottom: 8, left: 8 }}
            link={{ stroke: "var(--chart-other)", strokeOpacity: 0.35 }}
            node={((props: { x: number; y: number; width: number; height: number; payload: { name: string; group: string; value: number } }) => (
              <g>
                <rect x={props.x} y={props.y} width={props.width} height={Math.max(props.height, 2)} rx={3} fill={colorFor(props.payload.group)} />
                <text x={props.x + props.width + 6} y={props.y + props.height / 2} dy="0.35em" fontSize={11.5} fill="var(--chart-ink-2)">
                  {props.payload.name.length > 18 ? `${props.payload.name.slice(0, 17)}…` : props.payload.name} · {formatMoney(props.payload.value, currency, { compact: true })}
                </text>
              </g>
            )) as never}>
            <Tooltip content={(p) => <Tip {...(p as object)} unit="money" currency={currency} />} />
          </Sankey>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function TreemapView({ spec, currency, height }: { spec: Extract<Spec, { form: "treemap" }>; currency: string; height: number }) {
  const parents = spec.data.map((p) => p.name);
  const data = spec.data.map((p, i) => ({ ...p, fill: i < 7 ? SERIES[i] : OTHER }));
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <Treemap data={data} dataKey="value" nameKey="name" isAnimationActive={false}
          content={((props: { x: number; y: number; width: number; height: number; name: string; depth: number; root?: { name: string }; value: number }) => {
            if (props.depth !== 2) return <g />;
            const idx = parents.indexOf(props.root?.name ?? "");
            const fill = idx >= 0 && idx < 7 ? SERIES[idx] : OTHER;
            return (
              <g>
                <rect x={props.x} y={props.y} width={props.width} height={props.height} rx={4} fill={fill} stroke="var(--bg-elevated)" strokeWidth={2} />
                {props.width > 70 && props.height > 30 && (
                  <text x={props.x + 6} y={props.y + 16} fontSize={11.5} fill="#fff">{props.name.slice(0, Math.floor(props.width / 7))}</text>
                )}
              </g>
            );
          }) as never}>
          <Tooltip content={(p) => <Tip {...(p as object)} unit="money" currency={currency} />} />
        </Treemap>
      </ResponsiveContainer>
    </div>
  );
}

export function DataTable({ spec, currency }: { spec: Spec; currency: string }) {
  const { columns, rows } = toTable(spec);
  return (
    <div className="max-h-[320px] overflow-auto rounded-[var(--radius-md)] border border-border">
      <table className="w-full text-[13px]">
        <thead className="sticky top-0 bg-bg-elevated">
          <tr>{columns.map((c) => <th key={c.key} scope="col" className={cn("px-3 py-2 font-medium text-muted", c.unit === "text" ? "text-left" : "text-right")}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-border">
              {columns.map((c) => (
                <td key={c.key} className={cn("px-3 py-1.5", c.unit === "text" ? "text-left" : "text-right tabular")}>
                  {c.key === "bucket" ? String(r[c.key]).split("|").map((v) => formatMoney(Number(v), currency, { compact: true })).join(" – ") : fmt(r[c.key], c.unit, currency)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ChartBody({ spec, currency, height = 240 }: { spec: Spec; currency: string; height?: number }) {
  switch (spec.form) {
    case "cartesian": return <Cartesian spec={spec} currency={currency} height={height} />;
    case "donut": return <Donut spec={spec} currency={currency} height={height} />;
    case "heatmap": return <Heatmap spec={spec} currency={currency} />;
    case "calendar": return <Calendar spec={spec} currency={currency} />;
    case "list": return <List spec={spec} currency={currency} />;
    case "waterfall": return <Waterfall spec={spec} currency={currency} height={height} />;
    case "sankey": return <SankeyView spec={spec} currency={currency} height={Math.max(height, 320)} />;
    case "treemap": return <TreemapView spec={spec} currency={currency} height={height} />;
    default: return <p className="py-10 text-center text-[13.5px] text-subtle">Not enough data for this period yet.</p>;
  }
}

/** A card with title, description and a chart / table toggle. */
export function ChartCard({ chart, currency, height, className, action, spec: given }: { chart: ChartPayload; currency: string; height?: number; className?: string; action?: ReactNode; spec?: Spec }) {
  const [table, setTable] = useState(false);
  const spec = given ?? toSpec(chart);
  return (
    <section className={cn("glass flex flex-col rounded-[var(--radius-xl)] p-5", className)} aria-label={chart.title}>
      <header className="mb-4 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold tracking-tight">{chart.title}</h3>
          <p className="mt-0.5 text-[12.5px] text-muted">{chart.description}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {action}
          {spec.form !== "empty" && (
            <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table} title={table ? "Show chart" : "Show as table"}
              className="grid size-8 place-items-center rounded-lg text-subtle hover:bg-accent-soft hover:text-fg">
              {table ? <BarChart3 className="size-4" /> : <Table2 className="size-4" />}
              <span className="sr-only">{table ? "Show chart" : "Show as table"}</span>
            </button>
          )}
        </div>
      </header>
      <div className="flex-1">{table ? <DataTable spec={spec} currency={currency} /> : <ChartBody spec={spec} currency={currency} height={height} />}</div>
    </section>
  );
}
