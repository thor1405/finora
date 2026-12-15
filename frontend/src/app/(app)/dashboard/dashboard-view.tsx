"use client";

import { useState } from "react";
import Link from "next/link";
import { motion, Reorder } from "motion/react";
import { ArrowDown, ArrowRight, ArrowUp, CalendarClock, Command, Eye, EyeOff, GripVertical, LayoutGrid, Plus, Sparkles, Wallet } from "lucide-react";
import { toast } from "sonner";
import { ChartCard } from "@/components/charts/charts";
import type { ChartPayload } from "@/components/charts/spec";
import { EmptyState, EstimateNote } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Progress, STATUS_LABEL } from "@/components/finance/progress";
import { TransactionForm } from "@/components/finance/transaction-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { AnimatedNumber } from "@/components/ui/animated-number";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Modal } from "@/components/ui/modal";
import { useApi } from "@/hooks/use-api";
import { useSession, useUpdatePreferences } from "@/hooks/use-session";
import type { Txn, Wallet as WalletT } from "@/lib/finance";
import { formatMoney } from "@/lib/money";
import { fadeUp, staggerContainer } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

type Dash = {
  currency: string; has_data: boolean;
  overview: { income_minor: number; expense_minor: number; net_minor: number; expense_change_pct: number | null; savings_rate_pct: number | null; transaction_count: number };
  balances: { total_minor: number; assets_minor: number; liabilities_minor: number; liquid_minor: number; estimated: boolean; wallets: WalletT[] };
  debts_minor: number; net_worth_minor: number; emergency_fund: { months_covered: number | null; target_months: number };
  budgets: { items: { id: string; name: string; spent_minor: number; available_minor: number; used_pct: number; status: string }[]; over: number };
  upcoming: { date: string; type: string; title: string; amount_minor: number; kind: string }[];
  month_end: { projected_spend_minor: number; projected_end_balance_minor: number; days_left: number; shortage_date: string | null; confidence: string } | null;
  health: { score: number | null; band: string | null; focus: { key: string; tip: string }[]; disclaimer: string } | null;
  goals: { id: string; name: string; pct: number; saved_minor: number; target_minor: number; status: string; currency: string }[];
  insights: { tone: string; text: string }[]; briefing: { title: string; lines: string[] } | null; recent: Txn[];
};

const WIDGETS: Record<string, { title: string; span: string }> = {
  balance: { title: "Balance & net worth", span: "md:col-span-4" },
  health: { title: "Financial health", span: "md:col-span-2" },
  month: { title: "This month", span: "md:col-span-3" },
  month_end: { title: "Month-end forecast", span: "md:col-span-3" },
  spending: { title: "Spending by category", span: "md:col-span-3" },
  budgets: { title: "Budgets", span: "md:col-span-3" },
  upcoming: { title: "Upcoming bills", span: "md:col-span-2" },
  goals: { title: "Goals", span: "md:col-span-2" },
  briefing: { title: "Briefing & insights", span: "md:col-span-2" },
  recent: { title: "Recent transactions", span: "md:col-span-6" },
};
const DEFAULT_ORDER = Object.keys(WIDGETS);

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function DashboardView() {
  const { data: user } = useSession();
  const dash = useApi<Dash>("/dashboard");
  const spending = useApi<{ charts: ChartPayload[] }>("/analytics?charts=spending_by_category&period=month");
  const openPalette = useUi((s) => s.setCommandOpen);
  const mode = useUi((s) => s.motionMode);
  const [adding, setAdding] = useState(false);
  const [customizing, setCustomizing] = useState(false);
  if (!user || !dash.data) return <PageSkeleton />;
  const d = dash.data;
  const layout = user.preferences?.dashboard_layout;
  const order = [...(layout?.order ?? []).filter((k) => k in WIDGETS), ...DEFAULT_ORDER.filter((k) => !(layout?.order ?? []).includes(k))];
  const hidden = new Set(layout?.hidden ?? []);
  const first = user.full_name?.split(" ")[0];
  const c = d.currency;

  const body: Record<string, React.ReactNode> = {
    balance: (
      <Card className="flex h-full flex-col justify-between p-6">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-[13px] text-muted">Total balance across wallets</p>
            <p className="mt-2 text-[40px] font-semibold leading-none tracking-[-0.03em] tabular">
              {d.balances.estimated && <span className="text-subtle" title="Includes converted currencies (estimate)">≈ </span>}
              <AnimatedNumber value={d.balances.total_minor} format={(n) => formatMoney(Math.round(n), c)} />
            </p>
            <p className="mt-3 text-[13.5px] text-muted">Net worth after loans <Money minor={d.net_worth_minor} currency={c} className="font-medium text-fg" /> · liquid <Money minor={d.balances.liquid_minor} currency={c} /></p>
          </div>
          <span className="grid size-11 place-items-center rounded-2xl bg-accent-soft text-accent"><Wallet className="size-5" /></span>
        </div>
        <div className="mt-5 flex flex-wrap gap-2">{d.balances.wallets.slice(0, 6).map((w) => <span key={w.id} className="rounded-full bg-bg-sunken px-3 py-1 text-[12.5px]">{w.name} <Money minor={w.balance_minor} currency={w.currency} className="text-muted" /></span>)}</div>
      </Card>
    ),
    health: (
      <Card className="h-full p-6">
        <p className="text-[13px] text-muted">Financial health</p>
        {d.health?.score != null ? (
          <>
            <p className="mt-2 text-[40px] font-semibold leading-none">{d.health.score}<span className="text-[16px] text-subtle">/100</span></p>
            <Badge className="mt-2" tone={d.health.score >= 70 ? "positive" : d.health.score >= 45 ? "warning" : "negative"}>{d.health.band}</Badge>
            {d.health.focus[0] && <p className="mt-3 text-[13px] text-muted">Next: {d.health.focus[0].tip}</p>}
            <Link href="/insights" className="mt-3 inline-flex items-center gap-1 text-[13px] text-accent">Breakdown <ArrowRight className="size-3.5" /></Link>
          </>
        ) : <p className="mt-3 text-[13.5px] text-muted">Appears after a month of records.</p>}
      </Card>
    ),
    month: (
      <Card className="h-full p-6">
        <p className="text-[13px] text-muted">This month</p>
        <div className="mt-3 grid grid-cols-3 gap-3 text-[13px]">
          <div><p className="text-subtle">Income</p><Money minor={d.overview.income_minor} currency={c} className="text-[18px] font-semibold" /></div>
          <div><p className="text-subtle">Spent</p><Money minor={d.overview.expense_minor} currency={c} className="text-[18px] font-semibold" /></div>
          <div><p className="text-subtle">Saved</p><Money minor={d.overview.net_minor} currency={c} tone="auto" className="text-[18px] font-semibold" /></div>
        </div>
        <p className="mt-3 text-[13px] text-muted">{d.overview.savings_rate_pct !== null ? `Savings rate ${d.overview.savings_rate_pct}%. ` : ""}{d.overview.expense_change_pct !== null ? `Spending ${d.overview.expense_change_pct > 0 ? "up" : "down"} ${Math.abs(d.overview.expense_change_pct)}% vs last month at this point.` : ""}</p>
        <p className="mt-1 text-[12.5px] text-subtle">Emergency fund: {d.emergency_fund.months_covered ?? "—"} of {d.emergency_fund.target_months} months</p>
      </Card>
    ),
    month_end: d.month_end ? (
      <Card className="h-full p-6">
        <p className="text-[13px] text-muted">Month-end forecast · {d.month_end.days_left} days left</p>
        <p className="mt-2 text-[15px]">Projected spending <Money minor={d.month_end.projected_spend_minor} currency={c} className="font-semibold" /></p>
        <p className="text-[15px]">Balance at month end ≈ <Money minor={d.month_end.projected_end_balance_minor} currency={c} className="font-semibold" /></p>
        {d.month_end.shortage_date ? <p className="mt-2 text-[13.5px] text-negative">You may run short around {d.month_end.shortage_date}.</p> : null}
        <div className="mt-3"><EstimateNote>Confidence {d.month_end.confidence}. Based on your usual spending pace and scheduled items.</EstimateNote></div>
      </Card>
    ) : <Card className="h-full p-6 text-[13.5px] text-muted">Forecast appears once you have transactions.</Card>,
    spending: spending.data?.charts[0] ? <ChartCard chart={spending.data.charts[0]} currency={c} height={200} className="h-full" /> : <Card className="h-full p-6"><PageSkeleton /></Card>,
    budgets: (
      <Card className="h-full pb-5">
        <CardHeader title="Budgets" description={d.budgets.over ? `${d.budgets.over} over limit` : undefined} action={<Link href="/budgets" className="text-[13px] text-accent">All</Link>} />
        {d.budgets.items.length === 0 ? <p className="px-6 pt-3 text-[13.5px] text-muted">No budgets yet. <Link href="/budgets" className="text-accent underline">Create one</Link></p> : (
          <ul className="mt-3 space-y-3 px-6">{d.budgets.items.map((b) => (
            <li key={b.id} className="text-[13px]"><div className="flex justify-between"><span>{b.name}</span><span className="text-muted"><Money minor={b.spent_minor} currency={c} /> / <Money minor={b.available_minor} currency={c} /> · {(STATUS_LABEL[b.status] ?? STATUS_LABEL.ok).text}</span></div>
              <Progress className="mt-1" value={b.used_pct} status={b.status as never} label={`${b.name} used`} /></li>))}</ul>
        )}
      </Card>
    ),
    upcoming: (
      <Card className="h-full pb-5">
        <CardHeader title="Next 14 days" action={<CalendarClock className="size-4 text-violet" />} />
        <ul className="mt-3 space-y-2 px-6 text-[13px]">{d.upcoming.length === 0 ? <li className="text-muted">Nothing scheduled.</li> : d.upcoming.map((u, i) => (
          <li key={i} className="flex gap-2"><span className="w-12 shrink-0 tabular text-subtle">{u.date.slice(5)}</span><span className="flex-1 truncate">{u.title}</span><Money minor={u.kind === "income" ? u.amount_minor : -u.amount_minor} currency={c} tone="auto" /></li>))}</ul>
      </Card>
    ),
    goals: (
      <Card className="h-full pb-5">
        <CardHeader title="Goals" action={<Link href="/goals" className="text-[13px] text-accent">All</Link>} />
        <ul className="mt-3 space-y-3 px-6 text-[13px]">{d.goals.length === 0 ? <li className="text-muted">Set a goal — an emergency fund is a good start.</li> : d.goals.map((g) => (
          <li key={g.id}><div className="flex justify-between"><span className="truncate">{g.name}</span><span className="text-muted">{g.pct}%</span></div><Progress className="mt-1" value={g.pct} label={`${g.name} progress`} /></li>))}</ul>
      </Card>
    ),
    briefing: (
      <Card className="h-full pb-5">
        <CardHeader title={d.briefing?.title ?? "Briefing"} action={<Sparkles className="size-4 text-accent" />} />
        <ul className="mt-3 space-y-1.5 px-6 text-[13px] text-muted">
          {d.briefing?.lines.map((l) => <li key={l}>{l}</li>)}
          {d.insights.map((x) => <li key={x.text} className={x.tone === "warning" ? "text-warning" : "text-positive"}>{x.text}</li>)}
        </ul>
      </Card>
    ),
    recent: (
      <Card className="pb-3">
        <CardHeader title="Recent transactions" action={<Link href="/transactions" className="text-[13px] text-accent">See all</Link>} />
        <ul className="mt-2 divide-y divide-border px-6">{d.recent.map((t) => (
          <li key={t.id} className="flex items-center gap-3 py-2.5 text-[14px]"><span className="w-14 shrink-0 tabular text-[12.5px] text-subtle">{t.date.slice(5)}</span><span className="flex-1 truncate">{t.description || t.merchant || t.kind}</span>
            <Money minor={t.kind === "income" || t.kind === "refund" ? t.amount_minor : t.kind === "transfer" ? t.amount_minor : -t.amount_minor} currency={t.currency} tone={t.kind === "transfer" ? undefined : "auto"} /></li>))}</ul>
      </Card>
    ),
  };

  return (
    <>
      <PageHeader title={`${greeting()}${first ? `, ${first}` : ""}`} description={d.has_data ? "Here's where your money stands today." : "Your financial operating system is ready. Add your first wallet and transaction to bring it to life."}
        actions={<div className="flex gap-2"><Button variant="ghost" size="sm" onClick={() => setCustomizing(true)}><LayoutGrid /> Customize</Button><Button variant="secondary" size="sm" onClick={() => openPalette(true)}><Command /> Search</Button><Button size="sm" onClick={() => setAdding(true)}><Plus /> Add</Button></div>} />
      {!d.has_data ? (
        <Card>
          <EmptyState icon={Wallet} title="No transactions yet" body="FINORA never shows sample numbers as yours. Start with a wallet, then log a transaction, speak one, scan a receipt or import a statement."
            action={<div className="flex flex-wrap justify-center gap-2"><Button asChild size="sm" variant="secondary"><Link href="/wallets">Add wallet</Link></Button><Button size="sm" onClick={() => setAdding(true)}><Plus /> Add transaction</Button><Button asChild size="sm" variant="ghost"><Link href="/transactions">Import statement</Link></Button></div>} />
        </Card>
      ) : (
        <motion.div variants={staggerContainer(mode)} initial="hidden" animate="show" className="grid auto-rows-min gap-4 md:grid-cols-6">
          {order.filter((k) => !hidden.has(k)).map((k) => <motion.div key={k} layout variants={fadeUp(mode)} className={WIDGETS[k].span}>{body[k]}</motion.div>)}
        </motion.div>
      )}
      <TransactionForm open={adding} onOpenChange={setAdding} />
      <Customize open={customizing} onOpenChange={setCustomizing} order={order} hidden={hidden} />
    </>
  );
}

function Customize({ open, onOpenChange, order, hidden }: { open: boolean; onOpenChange: (v: boolean) => void; order: string[]; hidden: Set<string> }) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Customize dashboard" description="Drag to reorder, or use the arrow buttons. Saved to your account.">
      {open && <CustomizeBody initialOrder={order} initialHidden={hidden} done={() => onOpenChange(false)} />}
    </Modal>
  );
}

function CustomizeBody({ initialOrder, initialHidden, done }: { initialOrder: string[]; initialHidden: Set<string>; done: () => void }) {
  const [order, setOrder] = useState(initialOrder);
  const [hidden, setHidden] = useState(initialHidden);
  const update = useUpdatePreferences();
  const move = (i: number, delta: number) => { const n = [...order]; const [x] = n.splice(i, 1); n.splice(i + delta, 0, x); setOrder(n); };
  function save(next: { order: string[]; hidden: string[] } | null) {
    update.mutate({ dashboard_layout: next }, { onSuccess: () => { toast.success("Dashboard saved"); done(); }, onError: (e) => toast.error(e.message) });
  }
  return (
    <div className="space-y-4">
      <Reorder.Group axis="y" values={order} onReorder={setOrder} className="space-y-1.5">
        {order.map((k, i) => (
          <Reorder.Item key={k} value={k} className={cn("flex cursor-grab items-center gap-2 rounded-[var(--radius-md)] border border-border bg-bg-elevated px-3 py-2 text-[14px] active:cursor-grabbing", hidden.has(k) && "opacity-50")}>
            <GripVertical className="size-4 text-subtle" /><span className="flex-1">{WIDGETS[k].title}</span>
            <button type="button" aria-label={`Move ${WIDGETS[k].title} up`} disabled={i === 0} onClick={() => move(i, -1)} className="p-1 text-subtle hover:text-fg disabled:opacity-30"><ArrowUp className="size-3.5" /></button>
            <button type="button" aria-label={`Move ${WIDGETS[k].title} down`} disabled={i === order.length - 1} onClick={() => move(i, 1)} className="p-1 text-subtle hover:text-fg disabled:opacity-30"><ArrowDown className="size-3.5" /></button>
            <button type="button" aria-label={hidden.has(k) ? `Show ${WIDGETS[k].title}` : `Hide ${WIDGETS[k].title}`} aria-pressed={!hidden.has(k)}
              onClick={() => setHidden((h) => { const n = new Set(h); if (n.has(k)) n.delete(k); else n.add(k); return n; })} className="p-1 text-subtle hover:text-fg">
              {hidden.has(k) ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button>
          </Reorder.Item>
        ))}
      </Reorder.Group>
      <div className="flex justify-between gap-2"><Button variant="ghost" onClick={() => save(null)}>Reset</Button><Button onClick={() => save({ order, hidden: [...hidden] })} loading={update.isPending}>Save layout</Button></div>
    </div>
  );
}
