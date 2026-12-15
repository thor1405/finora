"use client";

import { useState } from "react";
import { Goal as GoalIcon, Minus, Plus, Trash2 } from "lucide-react";
import { EmptyState } from "@/components/finance/empty-state";
import { Money } from "@/components/finance/money";
import { Progress, STATUS_LABEL } from "@/components/finance/progress";
import { SimpleFormModal } from "@/components/finance/simple-form";
import { PageHeader } from "@/components/shell/page-header";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useApi, useApiMutation, useBaseCurrency, omitId } from "@/hooks/use-api";

type Goal = { id: string; name: string; kind: string; target_minor: number; saved_minor: number; remaining_minor: number; pct: number; target_date: string | null; months_left: number | null;
  required_monthly_minor: number | null; recent_monthly_pace_minor: number; projected_completion: string | null; status: string; priority: number; currency: string };
type Goals = { goals: Goal[]; allocated_minor: number; assets_minor: number; over_allocated: boolean; note: string };
const KINDS = [["emergency_fund", "Emergency fund"], ["vacation", "Vacation"], ["vehicle", "Vehicle"], ["home", "Home"], ["education", "Education"], ["wedding", "Wedding"], ["gadget", "Gadget"], ["retirement", "Retirement"], ["debt_free", "Debt-free"], ["other", "Other"]] as const;
const INV = ["/goals", "/dashboard", "/health-score", "/achievements"];

export function GoalsView() {
  const currency = useBaseCurrency();
  const data = useApi<Goals>("/goals");
  const [creating, setCreating] = useState(false);
  const [moving, setMoving] = useState<{ goal: Goal; sign: 1 | -1 } | null>(null);
  const [allocAmount, setAllocAmount] = useState<number | null>(null);
  const create = useApiMutation<object>("POST", "/goals", { invalidate: INV, success: "Goal created", onSuccess: () => setCreating(false) });
  const remove = useApiMutation<string>("DELETE", (id) => `/goals/${id}`, { invalidate: INV, success: "Goal deleted" });
  const contribute = useApiMutation<{ id: string; amount_minor: number; note: string | null }>("POST", (b) => `/goals/${b.id}/contributions`, { invalidate: INV, success: "Goal updated", onSuccess: () => setMoving(null), body: omitId });
  const alloc = useApi<{ goal_id: string; name: string; amount_minor: number }[]>(allocAmount ? `/goals/allocation?monthly_amount_minor=${allocAmount}` : null);
  const [allocOpen, setAllocOpen] = useState(false);
  if (!data.data) return <PageSkeleton />;
  const d = data.data;

  return (
    <>
      <PageHeader title="Goals" description={d.note} actions={<div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => setAllocOpen(true)} disabled={!d.goals.length}>Split a monthly amount</Button><Button size="sm" onClick={() => setCreating(true)}><Plus /> New goal</Button></div>} />
      {d.over_allocated && <p className="mb-4 text-[13.5px] text-warning">Your goal earmarks (<Money minor={d.allocated_minor} currency={currency} />) are more than the money in your wallets (<Money minor={d.assets_minor} currency={currency} />).</p>}
      {alloc.data && (
        <Card spotlight={false} className="mb-4 p-5 text-[14px]">
          <p className="font-medium">Suggested split by priority and deadline</p>
          <ul className="mt-2 space-y-1">{alloc.data.map((a) => <li key={a.goal_id ?? a.name} className="flex"><span>{a.name}</span><span className="ml-auto"><Money minor={a.amount_minor} currency={currency} /></span></li>)}</ul>
        </Card>
      )}
      {d.goals.length === 0 ? (
        <Card><EmptyState icon={GoalIcon} title="No goals yet" body="An emergency fund is a great first goal. FINORA tracks progress; your money stays where it is." /></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {d.goals.map((g) => {
            const st = STATUS_LABEL[g.status] ?? STATUS_LABEL.no_deadline;
            return (
              <Card key={g.id} className="p-5">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1"><p className="truncate font-semibold">{g.name}</p><p className="text-[12.5px] text-subtle">{KINDS.find((k) => k[0] === g.kind)?.[1]} · priority {g.priority}</p></div>
                  <Badge tone={st.tone}>{st.text}</Badge>
                </div>
                <p className="mt-4 text-[22px] font-semibold"><Money minor={g.saved_minor} currency={g.currency} /> <span className="text-[14px] font-normal text-muted">of <Money minor={g.target_minor} currency={g.currency} /></span></p>
                <Progress className="mt-2" value={g.pct} label={`${g.name} progress`} />
                <div className="mt-3 space-y-1 text-[12.5px] text-muted">
                  {g.target_date && <p>Target {g.target_date}{g.required_monthly_minor ? <> · needs <Money minor={g.required_monthly_minor} currency={g.currency} />/month</> : null}</p>}
                  <p>Recent pace <Money minor={g.recent_monthly_pace_minor} currency={g.currency} />/month{g.projected_completion ? ` · on pace for ${g.projected_completion.slice(0, 7)} (estimate)` : ""}</p>
                </div>
                <div className="mt-4 flex gap-1">
                  <Button size="sm" variant="secondary" onClick={() => setMoving({ goal: g, sign: 1 })}><Plus /> Add</Button>
                  <Button size="sm" variant="ghost" onClick={() => setMoving({ goal: g, sign: -1 })} disabled={!g.saved_minor}><Minus /> Withdraw</Button>
                  <Button size="icon" variant="ghost" className="ml-auto" aria-label={`Delete ${g.name}`} onClick={() => confirm(`Delete goal ${g.name}?`) && remove.mutate(g.id)}><Trash2 /></Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      <SimpleFormModal open={creating} onOpenChange={setCreating} title="New goal" currency={currency} busy={create.isPending} submitLabel="Create goal"
        fields={[{ name: "name", label: "Name", type: "text", required: true, maxLength: 60 }, { name: "kind", label: "Type", type: "select", options: KINDS },
          { name: "target_minor", label: "Target", type: "money", required: true }, { name: "target_date", label: "Target date (optional)", type: "date" },
          { name: "priority", label: "Priority (1 = highest)", type: "number", min: 1, max: 5, initial: "3" }]}
        onSubmit={(v) => create.mutate({ ...v, target_date: v.target_date || undefined })} />
      <SimpleFormModal open={!!moving} onOpenChange={(o) => !o && setMoving(null)} title={moving?.sign === 1 ? `Add to ${moving.goal.name}` : `Withdraw from ${moving?.goal.name ?? ""}`}
        description="This records an earmark. Move the actual money yourself if it's kept in another account." currency={currency} busy={contribute.isPending}
        fields={[{ name: "amount", label: "Amount", type: "money", required: true }, { name: "note", label: "Note (optional)", type: "text", maxLength: 200 }]}
        onSubmit={(v) => moving && contribute.mutate({ id: moving.goal.id, amount_minor: Number(v.amount) * moving.sign, note: (v.note as string) || null })} />
      <SimpleFormModal open={allocOpen} onOpenChange={setAllocOpen} title="Split a monthly amount" currency={currency} submitLabel="Suggest split"
        fields={[{ name: "amount", label: "Monthly amount to save", type: "money", required: true }]} onSubmit={(v) => { setAllocAmount(Number(v.amount)); setAllocOpen(false); }} />
    </>
  );
}
