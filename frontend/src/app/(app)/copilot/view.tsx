"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Bot, Send, ShieldCheck, User } from "lucide-react";
import Link from "next/link";
import { PageHeader } from "@/components/shell/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useApi } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";

export type CopilotAnswer = { question: string; answer: string; facts: string[]; estimates: string[]; suggestions: string[]; tool: string; provider: string; disclaimer: string };
type Status = { provider: string; available: boolean; reason: string | null; paid: boolean; consent: boolean };

const STARTERS = ["Can I afford a ₹30,000 phone?", "How much did I spend on food this month?", "What subscriptions do I have?", "Will I run short before month end?", "How is my financial health?", "Which debt should I pay first?"];

export function CopilotView() {
  const status = useApi<Status>("/copilot/status", { staleTime: 60_000 });
  const [messages, setMessages] = useState<({ role: "user"; text: string } | { role: "bot"; a: CopilotAnswer } | { role: "error"; text: string })[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages.length]);

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setMessages((m) => [...m, { role: "user", text: question }]);
    setQ("");
    setBusy(true);
    try {
      const a = await api<CopilotAnswer>("/copilot/ask", { method: "POST", json: { question } });
      setMessages((m) => [...m, { role: "bot", a }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "error", text: e instanceof ApiError ? e.message : "Something went wrong." }]);
    } finally {
      setBusy(false);
    }
  }

  const s = status.data;
  return (
    <div className="mx-auto flex max-w-3xl flex-col">
      <PageHeader title="Copilot" description="Answers are calculated from your own records first. Facts and estimates are labelled separately." />
      {s && (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
          <ShieldCheck className="size-4 text-accent" />
          {s.available && s.consent ? <span>Wording by <b>{s.provider}</b>{s.paid ? " (paid API)" : ""}. Only the computed facts and your pinned memories are sent — never raw transactions or your e-mail.</span>
            : s.available ? <span>An AI provider is configured, but you haven&apos;t allowed external processing. Answers stay on FINORA&apos;s built-in tools. <Link href="/settings" className="text-accent underline">Change in Settings</Link>.</span>
              : <span>{s.reason}</span>}
        </div>
      )}
      <Card spotlight={false} className="flex min-h-[420px] flex-col p-4">
        {messages.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-4 py-8 text-center">
            <span className="grid size-12 place-items-center rounded-2xl bg-accent-soft text-accent"><Bot className="size-5" /></span>
            <p className="text-[15px] font-medium">Ask about your money</p>
            <div className="flex max-w-xl flex-wrap justify-center gap-2">
              {STARTERS.map((t) => <button key={t} type="button" onClick={() => ask(t)} className="rounded-full border border-border px-3 py-1.5 text-[13px] text-muted hover:border-accent hover:text-fg">{t}</button>)}
            </div>
          </div>
        ) : (
          <div className="flex-1 space-y-4 overflow-y-auto" aria-live="polite">
            <AnimatePresence initial={false}>
              {messages.map((m, i) => (
                <motion.div key={i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={`flex gap-3 ${m.role === "user" ? "justify-end" : ""}`}>
                  {m.role !== "user" && <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><Bot className="size-4" /></span>}
                  <div className={`max-w-[85%] rounded-2xl px-4 py-3 text-[14.5px] ${m.role === "user" ? "bg-accent text-accent-fg" : m.role === "error" ? "bg-[color-mix(in_oklch,var(--negative)_10%,transparent)] text-negative" : "bg-bg-sunken"}`}>
                    {m.role === "bot" ? <AnswerBody a={m.a} /> : m.text}
                  </div>
                  {m.role === "user" && <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-bg-sunken text-muted"><User className="size-4" /></span>}
                </motion.div>
              ))}
            </AnimatePresence>
            {busy && <p className="pl-11 text-[13px] text-subtle">Working it out…</p>}
            <div ref={end} />
          </div>
        )}
        <form onSubmit={(e: FormEvent) => { e.preventDefault(); void ask(q); }} className="mt-4 flex gap-2">
          <Input aria-label="Question" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask anything about your finances…" maxLength={500} />
          <Button type="submit" size="icon" className="size-11" aria-label="Send" loading={busy}><Send /></Button>
        </form>
      </Card>
    </div>
  );
}

export function AnswerBody({ a }: { a: CopilotAnswer }) {
  return (
    <div className="space-y-2">
      <p>{a.answer}</p>
      {a.estimates.length > 0 && <div className="space-y-0.5">{a.estimates.map((e) => <p key={e} className="text-[13px] text-muted"><Badge tone="warning">estimate</Badge> {e}</p>)}</div>}
      {a.suggestions.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-[13px] text-muted">{a.suggestions.map((s) => <li key={s}>{s}</li>)}</ul>}
      <p className="flex flex-wrap items-center gap-2 text-[11.5px] text-subtle"><Badge>{a.tool}</Badge>{a.provider !== "local" && <Badge tone="violet">{a.provider}</Badge>}{a.disclaimer}</p>
    </div>
  );
}
