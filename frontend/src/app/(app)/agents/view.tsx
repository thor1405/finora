"use client";

import { useState } from "react";
import { Bot, Brain, Check, Pin, Play, Plus, Trash2, Workflow, X } from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useBaseCurrency, useCategories, omitId } from "@/hooks/use-api";
import { useUpdatePreferences } from "@/hooks/use-session";
import { api, ApiError } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { parseMoneyInput } from "@/lib/finance";
import type { Autopilot } from "@/lib/types";

type Tab = "agents" | "rules" | "memory";
export function AgentsView() {
  const [tab, setTab] = useState<Tab>("agents");
  return (
    <>
      <PageHeader title="Agents & rules" description="Automation that suggests and organises — it never moves money, pays, cancels or contacts anyone." />
      <Segmented label="Section" value={tab} onChange={setTab} className="mb-4" options={[{ value: "agents", label: "Agents & autopilot" }, { value: "rules", label: "Rules" }, { value: "memory", label: "Financial memory" }]} />
      {tab === "agents" && <Agents />}
      {tab === "rules" && <Rules />}
      {tab === "memory" && <Memory />}
    </>
  );
}

type AgentsT = { agents: { key: string; name: string; description: string }[]; runs: { id: string; agent: string; trigger: string; status: string; output: Record<string, number>; error: string | null; created_at: string }[]; autopilot: Autopilot; policy: string };
type Proposal = { id: string; agent: string; kind: string; title: string; detail: string; status: string; created_at: string };

function Agents() {
  const data = useApi<AgentsT>("/agents");
  const proposals = useApi<Proposal[]>("/proposals?status=pending");
  const prefs = useUpdatePreferences();
  const run = useApiMutation<{ agents?: string[] }, { status: string }[]>("POST", "/agents/run", { invalidate: ["/agents", "/proposals", "/notifications"], success: (r) => `Ran ${r.length} agent${r.length === 1 ? "" : "s"}${r.some((x) => x.status !== "ok") ? " (some failed — see history)" : ""}` });
  const resolve = useApiMutation<{ id: string; approve: boolean }>("POST", (b) => `/proposals/${encodeURIComponent(b.id)}`, { invalidate: ["/proposals", ...LEDGER_DEPENDENTS], body: omitId, success: "Done" });
  if (!data.data) return <PageSkeleton />;
  const ap = data.data.autopilot;
  const setAp = (patch: Partial<Autopilot>) => prefs.mutate({ autopilot: { ...ap, ...patch } }, { onSuccess: () => { toast.success("Autopilot updated"); void data.refetch(); }, onError: (e) => toast.error(e.message) });
  const lastRun = new Map<string, AgentsT["runs"][number]>();
  for (const r of data.data.runs) if (!lastRun.has(r.agent)) lastRun.set(r.agent, r);

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="space-y-4">
        <Card spotlight={false} className="pb-4">
          <CardHeader title={`Suggestions waiting (${proposals.data?.length ?? 0})`} description="Approving only changes records inside FINORA, such as a budget limit or goal earmark." />
          {proposals.data?.length === 0 ? <p className="px-6 pt-3 text-[13.5px] text-muted">Nothing to review.</p> : (
            <ul className="mt-3 divide-y divide-border px-6">
              {proposals.data?.map((p) => (
                <li key={p.id} className="flex flex-wrap items-start gap-3 py-3 text-[13.5px]">
                  <div className="min-w-0 flex-1"><p className="font-medium">{p.title}</p><p className="text-muted">{p.detail}</p><p className="mt-1 text-[12px] text-subtle">{p.agent.replace(/_/g, " ")} · {relativeTime(p.created_at)}</p></div>
                  <Button size="sm" onClick={() => resolve.mutate({ id: p.id, approve: true })}><Check /> Approve</Button>
                  <Button size="sm" variant="ghost" onClick={() => resolve.mutate({ id: p.id, approve: false })}><X /> Dismiss</Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card spotlight={false} className="pb-4">
          <CardHeader title="Agents" action={<Button size="sm" variant="secondary" onClick={() => run.mutate({})} loading={run.isPending}><Play /> Run all now</Button>} />
          <ul className="mt-3 divide-y divide-border px-6">
            {data.data.agents.map((a) => {
              const lr = lastRun.get(a.key);
              return (
                <li key={a.key} className="flex items-start gap-3 py-3 text-[13.5px]">
                  <Bot className="mt-0.5 size-4 text-accent" />
                  <div className="flex-1"><p className="font-medium">{a.name}</p><p className="text-muted">{a.description}</p>
                    {lr && <p className="mt-1 text-[12px] text-subtle">Last run {relativeTime(lr.created_at)} · {lr.status === "ok" ? Object.entries(lr.output).map(([k, v]) => `${v} ${k}`).join(", ") || "nothing new" : <span className="text-negative">failed: {lr.error}</span>}</p>}</div>
                  <Button size="sm" variant="ghost" onClick={() => run.mutate({ agents: [a.key] })}>Run</Button>
                </li>
              );
            })}
          </ul>
        </Card>
      </div>
      <Card spotlight={false} className="h-fit pb-5">
        <CardHeader title="Autopilot" description="Runs the agents once a day on the server." />
        <div className="mt-4 space-y-3 px-6 text-[14px]">
          {([["enabled", "Autopilot on"], ["daily_briefing", "Daily briefing"], ["weekly_review", "Weekly review"], ["monthly_report", "Monthly report"], ["cash_shortage_alerts", "Cash shortage alerts"], ["allow_agent_proposals", "Allow suggestions"]] as const).map(([k, l]) => (
            <div key={k} className="flex items-center justify-between gap-3"><span className={k === "enabled" ? "font-medium" : "text-muted"}>{l}</span><Switch checked={ap[k]} onCheckedChange={(v) => setAp({ [k]: v })} label={l} /></div>
          ))}
          <p className="pt-2 text-[12px] text-subtle">{data.data.policy}</p>
        </div>
      </Card>
    </div>
  );
}

type RuleT = { id: string; name: string; conditions: Cond; actions: { type: string; params: Record<string, string> }[]; priority: number; enabled: boolean; run_count?: number; last_matched_at?: string | null };
type Leaf = { field: string; operator: string; value?: unknown };
type Cond = { op: "all" | "any"; items: (Leaf | Cond)[] };
type RulesT = { items: RuleT[]; fields: Record<string, "number" | "text" | "list">; operators: Record<string, string[]>; actions: string[] };
const OP_LABEL: Record<string, string> = { eq: "is", neq: "is not", gt: ">", gte: "≥", lt: "<", lte: "≤", between: "between", contains: "contains", not_contains: "doesn't contain", starts_with: "starts with", in: "is one of", is_empty: "is empty", not_empty: "is set" };

function Rules() {
  const data = useApi<RulesT>("/rules");
  const [open, setOpen] = useState(false);
  const patch = useApiMutation<{ id: string; enabled: boolean }>("PATCH", (b) => `/rules/${b.id}`, { invalidate: ["/rules"], body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/rules/${id}`, { invalidate: ["/rules"], success: "Rule deleted" });
  const apply = useApiMutation<string, { changed: number }>("POST", (id) => `/rules/${id}/apply`, { invalidate: ["/rules", ...LEDGER_DEPENDENTS], body: () => undefined, success: (r) => `Updated ${r.changed} existing transactions` });
  if (!data.data) return <PageSkeleton />;
  return (
    <>
      <div className="mb-3 flex justify-end"><Button size="sm" onClick={() => setOpen(true)}><Plus /> New rule</Button></div>
      {data.data.items.length === 0 ? <Card><EmptyState icon={Workflow} title="No rules yet" body="E.g. “if merchant contains Swiggy, set category to Food delivery and add tag #takeaway”." /></Card> : (
        <Card spotlight={false} className="overflow-hidden">
          <ul className="divide-y divide-border">
            {data.data.items.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-[13.5px]">
                <div className="min-w-0 flex-1"><p className="font-medium">{r.name}</p>
                  <p className="text-muted">If {r.conditions.op === "any" ? "any" : "all"} of: {r.conditions.items.map((c) => "field" in c ? `${c.field.replace(/_minor$/, "")} ${OP_LABEL[c.operator] ?? c.operator} ${c.value ?? ""}` : "(group)").join("; ")} → {r.actions.map((a) => a.type.replace(/_/g, " ")).join(", ")}</p>
                  <p className="text-[12px] text-subtle">Matched {r.run_count ?? 0} times</p></div>
                <Switch checked={r.enabled} onCheckedChange={(v) => patch.mutate({ id: r.id, enabled: v })} label={`Enable ${r.name}`} />
                <Button size="sm" variant="ghost" onClick={() => confirm("Apply this rule to your existing transactions? Each change is recorded in the transaction's history.") && apply.mutate(r.id)}>Apply to past</Button>
                <Button size="icon" variant="ghost" aria-label={`Delete ${r.name}`} onClick={() => remove.mutate(r.id)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <RuleBuilder open={open} onOpenChange={setOpen} meta={data.data} />
    </>
  );
}

function RuleBuilder({ open, onOpenChange, meta }: { open: boolean; onOpenChange: (v: boolean) => void; meta: RulesT }) {
  return <Modal open={open} onOpenChange={onOpenChange} title="New rule" description="Rules run on every new transaction, in priority order." wide>{open && <RuleBody meta={meta} done={() => onOpenChange(false)} />}</Modal>;
}

function RuleBody({ meta, done }: { meta: RulesT; done: () => void }) {
  const currency = useBaseCurrency();
  const { data: cats } = useCategories();
  const [name, setName] = useState("");
  const [op, setOp] = useState<"all" | "any">("all");
  const [conds, setConds] = useState<{ field: string; operator: string; value: string }[]>([{ field: "merchant", operator: "contains", value: "" }]);
  const [actions, setActions] = useState<{ type: string; value: string }[]>([{ type: "set_category", value: "" }]);
  const [test, setTest] = useState<{ scanned: number; matched: number; examples: { id: string; date: string; description: string | null; amount_minor: number }[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const create = useApiMutation<object>("POST", "/rules", { invalidate: ["/rules"], success: "Rule created", onSuccess: done });

  function build() {
    const items = conds.map((c) => {
      const kind = meta.fields[c.field];
      const leaf: Leaf = { field: c.field, operator: c.operator };
      if (c.operator === "is_empty" || c.operator === "not_empty") return leaf;
      if (kind === "number") {
        const conv = (s: string) => (c.field === "amount_minor" ? parseMoneyInput(s, 2) : Number(s));
        leaf.value = c.operator === "between" ? c.value.split(/[-–,]/).map((s) => conv(s.trim())) : conv(c.value);
      } else leaf.value = c.operator === "in" ? c.value.split(",").map((s) => s.trim()).filter(Boolean) : c.value;
      return leaf;
    });
    const acts = actions.map((a) => ({
      type: a.type,
      params: a.type === "set_category" ? { category_id: a.value } : a.type === "add_tag" || a.type === "remove_tag" ? { tag: a.value } : a.type === "set_payment_method" ? { payment_method: a.value } : a.type === "notify" ? { title: a.value } : {},
    }));
    return { name: name.trim() || "Untitled rule", conditions: { op, items }, actions: acts };
  }
  async function dry() {
    setBusy(true);
    try { setTest(await api("/rules/test", { method: "POST", json: build() })); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Invalid rule"); } finally { setBusy(false); }
  }
  const fieldNames = Object.keys(meta.fields);
  return (
    <div className="space-y-4">
      <Field label="Rule name" htmlFor="ru-name"><Input id="ru-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></Field>
      <div className="flex items-center gap-2 text-[14px]">When <Select aria-label="Match" value={op} onChange={(e) => setOp(e.target.value as "all" | "any")} className="w-28"><option value="all">all</option><option value="any">any</option></Select> of these match:</div>
      {conds.map((c, i) => {
        const ops = meta.operators[meta.fields[c.field]] ?? [];
        const upd = (p: Partial<typeof c>) => setConds(conds.map((x, k) => (k === i ? { ...x, ...p } : x)));
        return (
          <div key={i} className="flex flex-wrap gap-2">
            <Select aria-label="Field" value={c.field} onChange={(e) => upd({ field: e.target.value, operator: meta.operators[meta.fields[e.target.value]][0] })} className="w-44">{fieldNames.map((f) => <option key={f} value={f}>{f === "amount_minor" ? `amount (${currency})` : f.replace(/_id$/, "").replace(/_/g, " ")}</option>)}</Select>
            <Select aria-label="Operator" value={c.operator} onChange={(e) => upd({ operator: e.target.value })} className="w-40">{ops.map((o) => <option key={o} value={o}>{OP_LABEL[o] ?? o}</option>)}</Select>
            {!["is_empty", "not_empty"].includes(c.operator) && (c.field === "category_id" ? (
              <Select aria-label="Category" value={c.value} onChange={(e) => upd({ value: e.target.value })} className="flex-1">{[<option key="" value="">Choose…</option>, ...(cats?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>) ?? [])]}</Select>
            ) : <Input aria-label="Value" value={c.value} onChange={(e) => upd({ value: e.target.value })} className="flex-1" placeholder={c.operator === "between" ? "100-500" : c.field === "weekday" ? "0 = Monday" : ""} />)}
            {conds.length > 1 && <Button size="icon" variant="ghost" aria-label="Remove condition" onClick={() => setConds(conds.filter((_, k) => k !== i))}><X /></Button>}
          </div>
        );
      })}
      <Button size="sm" variant="ghost" onClick={() => setConds([...conds, { field: "description", operator: "contains", value: "" }])}><Plus /> Condition</Button>
      <p className="text-[14px]">Then:</p>
      {actions.map((a, i) => {
        const upd = (p: Partial<typeof a>) => setActions(actions.map((x, k) => (k === i ? { ...x, ...p } : x)));
        return (
          <div key={i} className="flex gap-2">
            <Select aria-label="Action" value={a.type} onChange={(e) => upd({ type: e.target.value, value: "" })} className="w-48">{meta.actions.map((x) => <option key={x} value={x}>{x.replace(/_/g, " ")}</option>)}</Select>
            {a.type === "set_category" ? <Select aria-label="Category" value={a.value} onChange={(e) => upd({ value: e.target.value })} className="flex-1"><option value="">Choose…</option>{cats?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
              : a.type !== "mark_impulse" && <Input aria-label="Action value" value={a.value} onChange={(e) => upd({ value: e.target.value })} className="flex-1" placeholder={a.type === "notify" ? "Notification title" : a.type === "set_payment_method" ? "upi, cash, credit_card…" : "tag"} />}
            {actions.length > 1 && <Button size="icon" variant="ghost" aria-label="Remove action" onClick={() => setActions(actions.filter((_, k) => k !== i))}><X /></Button>}
          </div>
        );
      })}
      <Button size="sm" variant="ghost" onClick={() => setActions([...actions, { type: "add_tag", value: "" }])}><Plus /> Action</Button>
      {test && (
        <div className="rounded-[var(--radius-md)] bg-bg-sunken p-3 text-[13px]"><p className="font-medium">Matches {test.matched} of your last {test.scanned} transactions</p>
          <ul className="mt-1 text-muted">{test.examples.slice(0, 6).map((x) => <li key={x.id} className="flex gap-2"><span>{x.date}</span><span className="flex-1 truncate">{x.description}</span><Money minor={x.amount_minor} currency={currency} /></li>)}</ul></div>
      )}
      <div className="flex justify-end gap-2"><Button variant="ghost" onClick={dry} loading={busy}>Test on past data</Button><Button onClick={() => create.mutate(build())} loading={create.isPending}>Create rule</Button></div>
    </div>
  );
}

type Mem = { id: string; text: string; kind: string; pinned: boolean; created_at: string };
function Memory() {
  const list = useApi<Mem[]>("/memories");
  const [text, setText] = useState("");
  const [kind, setKind] = useState("fact");
  const create = useApiMutation<object>("POST", "/memories", { invalidate: ["/memories"], success: "Remembered", onSuccess: () => setText("") });
  const patch = useApiMutation<{ id: string; pinned: boolean }>("PATCH", (b) => `/memories/${b.id}`, { invalidate: ["/memories"], body: omitId });
  const remove = useApiMutation<string>("DELETE", (id) => `/memories/${id}`, { invalidate: ["/memories"], success: "Forgotten" });
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <Card spotlight={false} className="p-5">
        <p className="text-[13.5px] text-muted">Things you want FINORA to remember — plans, preferences, reminders. Stored encrypted; only what you write here, never inferred. Pinned memories give the Copilot context.</p>
        <form className="mt-3 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) create.mutate({ text: text.trim(), kind }); }}>
          <Input aria-label="Memory" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="I'm saving for a laptop by June" className="flex-1" />
          <Select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} className="w-32"><option value="fact">Fact</option><option value="preference">Preference</option><option value="plan">Plan</option><option value="reminder">Reminder</option></Select>
          <Button type="submit" loading={create.isPending}>Add</Button>
        </form>
      </Card>
      {list.data?.length === 0 ? <Card><EmptyState icon={Brain} title="Nothing remembered yet" /></Card> : (
        <ul className="space-y-2">
          {list.data?.map((m) => (
            <li key={m.id} className="glass flex items-center gap-3 rounded-[var(--radius-lg)] px-4 py-3 text-[14px]">
              <Badge>{m.kind}</Badge><span className="flex-1">{m.text}</span>
              <Button size="icon" variant="ghost" aria-label={m.pinned ? "Unpin" : "Pin"} aria-pressed={m.pinned} onClick={() => patch.mutate({ id: m.id, pinned: !m.pinned })}><Pin className={m.pinned ? "fill-current text-accent" : ""} /></Button>
              <Button size="icon" variant="ghost" aria-label="Forget" onClick={() => remove.mutate(m.id)}><Trash2 /></Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
