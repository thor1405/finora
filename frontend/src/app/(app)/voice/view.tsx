"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Mic, MicOff, Sparkles, Trash2 } from "lucide-react";
import { motion } from "motion/react";
import { toast } from "sonner";
import { AnswerBody, type CopilotAnswer } from "../copilot/view";
import { DraftEditor, draftFromMinor, draftToBody, type Draft } from "@/components/finance/draft-editor";
import { PageHeader } from "@/components/shell/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { invalidatePrefixes, LEDGER_DEPENDENTS, useApi } from "@/hooks/use-api";
import { api, ApiError } from "@/lib/api";
import { newIdempotencyKey } from "@/lib/finance";

type ParsedTxn = { source_text: string; kind: Draft["kind"]; amount_minor: number | null; currency: string; date: string; time: string | null; description: string | null;
  merchant: string | null; payment_method: string | null; tags: string[]; wallet_id: string | null; to_wallet_id?: string | null; category_id: string | null; confidence: number; needs: string[] };
type Parse = { intent: "log" | "query"; transactions: ParsedTxn[]; clarifications: string[]; note?: string; answer?: CopilotAnswer };
type VoiceStatus = { browser_speech: string; server_stt_available: boolean | null };

type Recognition = { lang: string; interimResults: boolean; continuous: boolean; start(): void; stop(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null; onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };

function getRecognition(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function VoiceView() {
  const qc = useQueryClient();
  const status = useApi<VoiceStatus>("/voice/status", { staleTime: Infinity });
  const [supported, setSupported] = useState<boolean | null>(null);
  const [lang, setLang] = useState("en-IN");
  const [listening, setListening] = useState(false);
  const [text, setText] = useState("");
  const [parse, setParse] = useState<Parse | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [busy, setBusy] = useState(false);
  const rec = useRef<Recognition | null>(null);

  // Feature detection must run on the client only.
  useEffect(() => { const id = requestAnimationFrame(() => setSupported(!!getRecognition())); return () => cancelAnimationFrame(id); }, []);

  function toggle() {
    if (listening) { rec.current?.stop(); return; }
    const Ctor = getRecognition();
    if (!Ctor) return;
    const r = new Ctor();
    r.lang = lang; r.interimResults = true; r.continuous = false;
    r.onresult = (e) => setText(Array.from(e.results).map((res) => res[0].transcript).join(" "));
    r.onend = () => setListening(false);
    r.onerror = (e) => { setListening(false); if (e.error !== "aborted") toast.error(e.error === "not-allowed" ? "Microphone permission was denied." : `Speech recognition error: ${e.error}`); };
    rec.current = r;
    setListening(true);
    r.start();
  }

  async function run() {
    if (!text.trim()) return;
    setBusy(true);
    try {
      const p = await api<Parse>("/voice/parse", { method: "POST", json: { text, source: listening ? "voice" : "text" } });
      setParse(p);
      setDrafts(p.transactions.map((t) => ({
        key: newIdempotencyKey("voice"), kind: t.kind, amount: draftFromMinor(t.amount_minor, t.currency), currency: t.currency, date: t.date, time: t.time,
        description: t.description ?? "", merchant: t.merchant ?? "", payment_method: t.payment_method ?? "", wallet_id: t.wallet_id ?? "", to_wallet_id: t.to_wallet_id ?? "",
        category_id: t.category_id ?? "", tags: t.tags,
      })));
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't understand that."); }
    finally { setBusy(false); }
  }

  async function commit() {
    const bodies = drafts.map(draftToBody);
    const bad = bodies.findIndex((b) => b.error);
    if (bad >= 0) return toast.error(`Entry ${bad + 1}: ${bodies[bad].error}`);
    setBusy(true);
    try {
      const r = await api<{ created: number }>("/voice/commit", { method: "POST", json: { transactions: bodies.map((b) => b.body), source: "voice" } });
      toast.success(`Saved ${r.created} transaction${r.created === 1 ? "" : "s"}.`);
      invalidatePrefixes(qc, LEDGER_DEPENDENTS);
      setParse(null); setDrafts([]); setText("");
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Save failed."); }
    finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Voice logging" description="Say or type things like “spent 250 on chai with UPI and 1.2k on groceries yesterday”. Hinglish works too." />
      <Card spotlight={false} className="p-6">
        <div className="flex flex-col items-center gap-4">
          <motion.button type="button" onClick={toggle} disabled={!supported} aria-pressed={listening} aria-label={listening ? "Stop listening" : "Start listening"}
            animate={listening ? { scale: [1, 1.08, 1] } : { scale: 1 }} transition={listening ? { repeat: Infinity, duration: 1.4 } : undefined}
            className={`grid size-20 place-items-center rounded-full text-white shadow-lg disabled:opacity-40 ${listening ? "bg-negative" : "bg-accent"}`}>
            {listening ? <MicOff className="size-8" /> : <Mic className="size-8" />}
          </motion.button>
          <div className="flex items-center gap-2 text-[12.5px] text-muted">
            <Select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} className="w-40"><option value="en-IN">English (India)</option><option value="hi-IN">Hindi / Hinglish</option><option value="en-US">English (US)</option><option value="en-GB">English (UK)</option></Select>
          </div>
          <p className="text-center text-[12.5px] text-subtle">
            {supported === false ? "This browser has no speech recognition — type below instead." : status.data?.browser_speech}
          </p>
        </div>
        <textarea aria-label="What did you spend or earn?" value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={1000} placeholder="Or type here…"
          className="mt-5 w-full rounded-[var(--radius-md)] border border-border-strong bg-bg-sunken/60 px-3 py-2 text-[15px] outline-none focus:border-accent focus:shadow-[0_0_0_4px_var(--accent-soft)]" />
        <div className="mt-3 flex justify-end"><Button onClick={run} loading={busy && !parse} disabled={!text.trim()}><Sparkles /> Understand</Button></div>
      </Card>

      {parse?.intent === "query" && parse.answer && <Card spotlight={false} className="mt-4 p-5 text-[14.5px]"><AnswerBody a={parse.answer} /></Card>}
      {parse?.intent === "log" && (
        <Card spotlight={false} className="mt-4 space-y-4 p-5">
          <div className="flex items-center justify-between"><h2 className="text-[15px] font-semibold">Review {drafts.length} entr{drafts.length === 1 ? "y" : "ies"}</h2><Badge tone="warning">Not saved yet</Badge></div>
          {parse.clarifications.map((c) => <p key={c} className="text-[13.5px] text-warning">{c}</p>)}
          {drafts.map((d, i) => (
            <div key={d.key} className="rounded-[var(--radius-lg)] border border-border p-3">
              <div className="mb-2 flex items-center gap-2 text-[12.5px] text-subtle">
                <span className="truncate">“{parse.transactions[i]?.source_text}”</span>
                <Badge tone={(parse.transactions[i]?.confidence ?? 0) >= 0.8 ? "positive" : "warning"}>{Math.round((parse.transactions[i]?.confidence ?? 0) * 100)}% sure</Badge>
                <button type="button" aria-label="Remove entry" className="ml-auto hover:text-negative" onClick={() => setDrafts(drafts.filter((x) => x.key !== d.key))}><Trash2 className="size-4" /></button>
              </div>
              <DraftEditor draft={d} onChange={(nd) => setDrafts(drafts.map((x) => (x.key === d.key ? nd : x)))} />
            </div>
          ))}
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => { setParse(null); setDrafts([]); }}>Discard</Button><Button onClick={commit} loading={busy} disabled={!drafts.length}>Save {drafts.length}</Button></div>
        </Card>
      )}
    </div>
  );
}
