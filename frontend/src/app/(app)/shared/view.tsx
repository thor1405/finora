"use client";

import { useState } from "react";
import { ArrowRight, Plus, Trash2, Users } from "lucide-react";
import { toast } from "sonner";
import { EmptyState } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { SimpleFormModal } from "@/components/finance/simple-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { LEDGER_DEPENDENTS, useApi, useApiMutation, useBaseCurrency, useWallets } from "@/hooks/use-api";
import { parseMoneyInput, todayIso } from "@/lib/finance";
import { CURRENCY_EXPONENTS } from "@/lib/money";

type Member = { id: string; name: string; linked: boolean; balance_minor: number };
type Group = { id: string; name: string; currency: string; is_owner: boolean; me: string | null; members: Member[]; my_balance_minor: number; settle_up: { from: string; to: string; amount_minor: number }[] };
type Detail = Group & { expenses: { id: string; description: string; amount_minor: number; paid_by: string; split: string; allocations: Record<string, number>; date: string }[]; settlements: { id: string; from: string; to: string; amount_minor: number; date: string }[] };

export function SharedView() {
  const currency = useBaseCurrency();
  const groups = useApi<Group[]>("/groups");
  const [active, setActive] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const create = useApiMutation<object, Group>("POST", "/groups", { invalidate: ["/groups"], success: "Group created", onSuccess: (g) => { setCreating(false); setActive(g.id); } });
  if (!groups.data) return <PageSkeleton />;
  const selected = active ?? groups.data[0]?.id ?? null;
  return (
    <>
      <PageHeader title="Shared expenses" description="Split bills with friends, family or flatmates. Members can be names only, or linked FINORA accounts by e-mail." actions={<Button size="sm" onClick={() => setCreating(true)}><Plus /> New group</Button>} />
      {groups.data.length === 0 ? <Card><EmptyState icon={Users} title="No groups yet" body="Create one for a trip, a flat or a dinner club." /></Card> : (
        <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
          <ul className="space-y-2">
            {groups.data.map((g) => (
              <li key={g.id}><button type="button" onClick={() => setActive(g.id)} aria-current={selected === g.id}
                className={`glass w-full rounded-[var(--radius-lg)] px-4 py-3 text-left text-[14px] ${selected === g.id ? "ring-2 ring-accent" : ""}`}>
                <p className="font-medium">{g.name}</p><p className="text-[12.5px] text-muted">{g.my_balance_minor === 0 ? "Settled" : g.my_balance_minor > 0 ? <>You&apos;re owed <Money minor={g.my_balance_minor} currency={g.currency} /></> : <>You owe <Money minor={-g.my_balance_minor} currency={g.currency} /></>}</p>
              </button></li>
            ))}
          </ul>
          {selected && <GroupDetail key={selected} id={selected} onLeft={() => setActive(null)} />}
        </div>
      )}
      <SimpleFormModal open={creating} onOpenChange={setCreating} title="New group" currency={currency} busy={create.isPending} description="Add members by name. Add an e-mail only if they have a FINORA account and you want them to see the group."
        fields={[{ name: "name", label: "Group name", type: "text", required: true, maxLength: 60 }, { name: "members", label: "Other members (comma separated names)", type: "text", placeholder: "Asha, Rahul" }]}
        onSubmit={(v) => create.mutate({ name: v.name, members: String(v.members ?? "").split(",").map((s) => s.trim()).filter(Boolean).slice(0, 49).map((name) => ({ name })) })} />
    </>
  );
}

function GroupDetail({ id, onLeft }: { id: string; onLeft: () => void }) {
  const g = useApi<Detail>(`/groups/${id}`);
  const [adding, setAdding] = useState(false);
  const [member, setMember] = useState(false);
  const inv = ["/groups", ...LEDGER_DEPENDENTS];
  const addMember = useApiMutation<object>("POST", `/groups/${id}/members`, { invalidate: ["/groups"], success: "Member added", onSuccess: () => setMember(false) });
  const settle = useApiMutation<object>("POST", `/groups/${id}/settlements`, { invalidate: ["/groups"], success: "Settlement recorded" });
  const delExp = useApiMutation<string>("DELETE", (eid) => `/groups/${id}/expenses/${eid}`, { invalidate: inv, success: "Expense removed" });
  const leave = useApiMutation<undefined>("POST", `/groups/${id}/leave`, { invalidate: ["/groups"], success: "Left group", onSuccess: onLeft });
  if (!g.data) return <PageSkeleton />;
  const d = g.data;
  const name = new Map(d.members.map((m) => [m.id, m.id === d.me ? "You" : m.name]));
  return (
    <div className="space-y-4">
      <Card spotlight={false} className="pb-4">
        <CardHeader title={d.name} description={`${d.members.length} members · ${d.currency}`} action={<div className="flex gap-1"><Button size="sm" variant="ghost" onClick={() => setMember(true)}><Plus /> Member</Button><Button size="sm" onClick={() => setAdding(true)}><Plus /> Expense</Button></div>} />
        <ul className="mt-3 grid gap-2 px-6 sm:grid-cols-2">{d.members.map((m) => <li key={m.id} className="flex items-center gap-2 rounded-[var(--radius-md)] bg-bg-sunken px-3 py-2 text-[13.5px]"><span className="flex-1">{name.get(m.id)}{m.linked && m.id !== d.me ? <Badge className="ml-1" tone="accent">linked</Badge> : null}</span><Money minor={m.balance_minor} currency={d.currency} tone="auto" sign /></li>)}</ul>
        {d.settle_up.length > 0 && (
          <div className="mx-6 mt-4 rounded-[var(--radius-md)] border border-border p-3 text-[13.5px]"><p className="mb-2 font-medium">Simplest way to settle</p>
            {d.settle_up.map((s, i) => <p key={i} className="flex items-center gap-2 py-0.5">{name.get(s.from)} <ArrowRight className="size-3.5 text-subtle" /> {name.get(s.to)}<Money minor={s.amount_minor} currency={d.currency} className="ml-auto font-medium" />
              <Button size="sm" variant="ghost" onClick={() => settle.mutate({ from_member: s.from, to_member: s.to, amount_minor: s.amount_minor, date: todayIso() })}>Mark paid</Button></p>)}
            <p className="mt-1 text-[12px] text-subtle">“Mark paid” only records it — settle the money with your usual app.</p></div>
        )}
      </Card>
      <Card spotlight={false} className="pb-4">
        <CardHeader title="Expenses" />
        <ul className="mt-2 divide-y divide-border px-6 text-[13.5px]">
          {d.expenses.length === 0 && <li className="py-2 text-muted">No expenses yet.</li>}
          {d.expenses.map((e) => <li key={e.id} className="flex items-center gap-3 py-2"><span className="tabular text-subtle">{e.date}</span><span className="flex-1">{e.description} <span className="text-subtle">· paid by {name.get(e.paid_by)} · {e.split}</span></span><Money minor={e.amount_minor} currency={d.currency} />
            <Button size="icon" variant="ghost" aria-label={`Remove ${e.description}`} onClick={() => delExp.mutate(e.id)}><Trash2 /></Button></li>)}
          {d.settlements.map((s) => <li key={s.id} className="flex items-center gap-3 py-2 text-muted"><span className="tabular text-subtle">{s.date}</span><span className="flex-1">{name.get(s.from)} paid {name.get(s.to)}</span><Money minor={s.amount_minor} currency={d.currency} /></li>)}
        </ul>
        {!d.is_owner && <div className="mt-3 px-6"><Button size="sm" variant="ghost" onClick={() => confirm("Leave this group?") && leave.mutate(undefined)}>Leave group</Button></div>}
      </Card>
      <ExpenseModal open={adding} onOpenChange={setAdding} group={d} names={name} />
      <SimpleFormModal open={member} onOpenChange={setMember} title="Add member" currency={d.currency} busy={addMember.isPending}
        fields={[{ name: "name", label: "Name", type: "text", maxLength: 40 }, { name: "email", label: "FINORA account e-mail (optional)", type: "text", hint: "Only links if that person already has an account." }]}
        onSubmit={(v) => { if (!v.name && !v.email) return toast.error("Enter a name or e-mail."); addMember.mutate(Object.fromEntries(Object.entries(v).filter(([, x]) => x))); }} />
    </div>
  );
}

function ExpenseModal({ open, onOpenChange, group, names }: { open: boolean; onOpenChange: (v: boolean) => void; group: Detail; names: Map<string, string> }) {
  return <Modal open={open} onOpenChange={onOpenChange} title="Add shared expense" wide>{open && <ExpenseBody group={group} names={names} done={() => onOpenChange(false)} />}</Modal>;
}

function ExpenseBody({ group, names, done }: { group: Detail; names: Map<string, string>; done: () => void }) {
  const { data: wallets } = useWallets();
  const [desc, setDesc] = useState("");
  const [amount, setAmount] = useState("");
  const [paidBy, setPaidBy] = useState(group.me ?? group.members[0].id);
  const [split, setSplit] = useState("equal");
  const [members, setMembers] = useState<string[]>(group.members.map((m) => m.id));
  const [values, setValues] = useState<Record<string, string>>({});
  const [record, setRecord] = useState("");
  const add = useApiMutation<object>("POST", `/groups/${group.id}/expenses`, { invalidate: ["/groups", ...LEDGER_DEPENDENTS], success: "Expense added", onSuccess: done });
  function submit() {
    const minor = parseMoneyInput(amount, CURRENCY_EXPONENTS[group.currency] ?? 2);
    if (!desc.trim() || !minor) return toast.error("Description and amount are required.");
    if (!members.length) return toast.error("Choose who shares it.");
    const vals: Record<string, number> = {};
    if (split !== "equal") for (const m of members) {
      const raw = values[m] ?? "";
      const n = split === "exact" ? parseMoneyInput(raw, CURRENCY_EXPONENTS[group.currency] ?? 2) : Number(raw);
      if (n === null || !Number.isFinite(n)) return toast.error(`Enter a value for ${names.get(m)}.`);
      vals[m] = n;
    }
    add.mutate({ description: desc.trim(), amount_minor: minor, paid_by: paidBy, member_ids: members, split, values: vals, ...(record && paidBy === group.me ? { record_wallet_id: record } : {}) });
  }
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Description" htmlFor="ge-d" className="sm:col-span-2"><Input id="ge-d" value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={120} autoFocus /></Field>
        <Field label={`Amount (${group.currency})`} htmlFor="ge-a"><Input id="ge-a" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="Paid by" htmlFor="ge-p"><Select id="ge-p" value={paidBy} onChange={(e) => setPaidBy(e.target.value)}>{group.members.map((m) => <option key={m.id} value={m.id}>{names.get(m.id)}</option>)}</Select></Field>
        <Field label="Split" htmlFor="ge-s"><Select id="ge-s" value={split} onChange={(e) => setSplit(e.target.value)}><option value="equal">Equally</option><option value="exact">Exact amounts</option><option value="shares">By shares</option><option value="percent">By percent</option></Select></Field>
        {paidBy === group.me && <Field label="Also record my payment in" htmlFor="ge-w"><Select id="ge-w" value={record} onChange={(e) => setRecord(e.target.value)}><option value="">Don&apos;t record</option>{wallets?.wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select></Field>}
      </div>
      <fieldset className="space-y-2"><legend className="mb-1 text-[13px] font-medium text-muted">Shared between</legend>
        {group.members.map((m) => (
          <div key={m.id} className="flex items-center gap-3 text-[14px]">
            <label className="flex flex-1 items-center gap-2"><input type="checkbox" checked={members.includes(m.id)} onChange={(e) => setMembers(e.target.checked ? [...members, m.id] : members.filter((x) => x !== m.id))} className="size-4 accent-[var(--accent)]" />{names.get(m.id)}</label>
            {split !== "equal" && members.includes(m.id) && <Input aria-label={`${split} for ${names.get(m.id)}`} value={values[m.id] ?? ""} onChange={(e) => setValues({ ...values, [m.id]: e.target.value })} className="w-32" placeholder={split === "percent" ? "%" : split === "shares" ? "shares" : "amount"} />}
          </div>
        ))}
      </fieldset>
      <div className="flex justify-end gap-2"><Button variant="ghost" onClick={done}>Cancel</Button><Button onClick={submit} loading={add.isPending}>Add expense</Button></div>
    </div>
  );
}
