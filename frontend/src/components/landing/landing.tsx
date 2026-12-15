"use client";

import { motion, useScroll, useTransform, type MotionValue } from "motion/react";
import Link from "next/link";
import { useRef } from "react";
import {
  ArrowRight, AudioLines, Bot, CalendarClock, Fingerprint, KeyRound, LineChart,
  Lock, Network, ScanLine, ShieldCheck, Sparkles,
} from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { AmbientBackground } from "@/components/visuals/ambient-background";
import { ShaderOrb } from "@/components/visuals/shader-orb";
import { ease, fadeUp, staggerContainer } from "@/lib/motion";
import { useUi } from "@/stores/ui";

const WORDS = ["Speak.", "Track.", "Understand.", "Grow."];

export function Landing() {
  const mode = useUi((s) => s.motionMode);
  return (
    <div className="relative overflow-x-clip">
      <AmbientBackground />
      <header className="fixed inset-x-0 top-0 z-40">
        <nav className="mx-auto mt-3 flex max-w-6xl items-center justify-between rounded-2xl px-4 py-2.5 glass sm:px-5" aria-label="Primary">
          <Link href="/" aria-label="FINORA home"><Logo /></Link>
          <div className="hidden items-center gap-7 text-[13px] text-muted md:flex">
            <a href="#story" className="hover:text-fg">How it works</a>
            <a href="#features" className="hover:text-fg">Features</a>
            <a href="#security" className="hover:text-fg">Security</a>
          </div>
          <div className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm"><Link href="/login">Sign in</Link></Button>
            <Button asChild size="sm" magnetic><Link href="/register">Get started</Link></Button>
          </div>
        </nav>
      </header>

      <main id="main">
        {/* ── Hero ─────────────────────────────────────────────────────── */}
        <section className="relative mx-auto grid min-h-[100svh] max-w-6xl items-center gap-8 px-5 pt-28 pb-16 lg:grid-cols-[1.1fr_1fr]">
          <motion.div variants={staggerContainer(mode, 0.09)} initial="hidden" animate="show">
            <motion.div variants={fadeUp(mode)}>
              <Badge tone="accent" className="mb-6"><Sparkles className="size-3" /> Personal financial intelligence</Badge>
            </motion.div>
            <h1 className="text-[clamp(2.6rem,6.2vw,5.2rem)] font-semibold leading-[0.98] tracking-[-0.035em]">
              {WORDS.map((w, i) => (
                <motion.span key={w} variants={fadeUp(mode, 24)} className={i === WORDS.length - 1 ? "text-gradient block" : "block"}>
                  {w}
                </motion.span>
              ))}
            </h1>
            <motion.p variants={fadeUp(mode)} className="mt-7 max-w-xl text-[17px] leading-relaxed text-muted">
              FINORA is a financial operating system that listens, keeps an accurate ledger, and explains your money in plain
              language. Every number comes from your own records — never invented.
            </motion.p>
            <motion.div variants={fadeUp(mode)} className="mt-9 flex flex-wrap items-center gap-3">
              <Button asChild size="lg" magnetic>
                <Link href="/register">Create your account <ArrowRight /></Link>
              </Button>
              <Button asChild size="lg" variant="secondary"><a href="#story">See how it works</a></Button>
            </motion.div>
          </motion.div>
          <motion.div
            initial={{ opacity: 0, scale: 0.92 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 1.4, ease: ease.outExpo, delay: 0.15 }}
            className="relative mx-auto w-full max-w-[560px]"
          >
            <ShaderOrb className="w-full" />
          </motion.div>
        </section>

        <ClarityStory />
        <Features />
        <Security />

        <section className="mx-auto max-w-4xl px-5 py-32 text-center">
          <h2 className="text-[clamp(2rem,4.5vw,3.4rem)] font-semibold tracking-[-0.03em]">
            Your money, <span className="text-gradient">finally legible.</span>
          </h2>
          <p className="mx-auto mt-5 max-w-xl text-muted">Start with a secure account. Your data stays yours: exportable and deletable at any time.</p>
          <Button asChild size="lg" magnetic className="mt-9"><Link href="/register">Get started <ArrowRight /></Link></Button>
        </section>
      </main>

      <footer className="border-t border-border py-10">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-5 text-[13px] text-subtle sm:flex-row">
          <Logo />
          <p>FINORA provides financial insights, not regulated financial advice.</p>
        </div>
      </footer>
    </div>
  );
}

/* ── Scroll story: scattered spending → ordered ledger → insight ───────────── */

// Illustrative, clearly labelled fictional examples used only for this animation.
const CHIPS = [
  { label: "Breakfast", amt: "₹150", x: -38, y: -30, r: -12 },
  { label: "Petrol", amt: "₹500", x: 34, y: -36, r: 9 },
  { label: "Streaming", amt: "₹299", x: -44, y: 18, r: 7 },
  { label: "Freelance", amt: "+₹5,000", x: 40, y: 24, r: -8 },
  { label: "Groceries", amt: "₹1,240", x: -6, y: 42, r: 4 },
  { label: "Metro", amt: "₹60", x: 8, y: -46, r: -5 },
];

function ClarityStory() {
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const headline = useTransform(scrollYProgress, [0, 0.35, 0.7], [0, 1, 2]);
  return (
    <section id="story" ref={ref} className="relative h-[260vh]">
      <div className="sticky top-0 flex h-[100svh] flex-col items-center justify-center overflow-hidden px-5">
        <StoryHeadline progress={headline} />
        <p className="sr-only">
          Illustrative example: breakfast ₹150, petrol ₹500, streaming ₹299, groceries ₹1,240 and metro ₹60 are captured as one ledger
          next to ₹5,000 of freelance income, showing ₹2,249 spent and 55% of the day&apos;s income kept.
        </p>
        {/* Decorative animation; the paragraph above is its text alternative. */}
        <div className="relative mt-10 h-[340px] w-full max-w-md" aria-hidden="true">
          {CHIPS.map((c, i) => (
            <StoryChip key={c.label} chip={c} index={i} progress={scrollYProgress} />
          ))}
          <StoryInsight progress={scrollYProgress} />
        </div>
        <p className="mt-6 text-[12px] text-subtle">Illustrative example with fictional amounts.</p>
      </div>
    </section>
  );
}

function StoryHeadline({ progress }: { progress: MotionValue<number> }) {
  const lines = ["Money scattered everywhere.", "Captured in one ledger.", "Understood at a glance."];
  return (
    <div className="relative h-[3.6rem] w-full max-w-3xl text-center sm:h-[4.4rem]">
      {lines.map((l, i) => (
        <HeadlineLine key={l} text={l} index={i} progress={progress} />
      ))}
    </div>
  );
}

function HeadlineLine({ text, index, progress }: { text: string; index: number; progress: MotionValue<number> }) {
  const opacity = useTransform(progress, [index - 0.6, index, index + 0.6], [0, 1, 0]);
  const y = useTransform(progress, [index - 1, index, index + 1], [30, 0, -30]);
  return (
    <motion.h2 style={{ opacity, y }} className="absolute inset-x-0 text-[clamp(1.8rem,4.4vw,3.2rem)] font-semibold tracking-[-0.03em]">
      {text}
    </motion.h2>
  );
}

function StoryChip({ chip, index, progress }: { chip: (typeof CHIPS)[number]; index: number; progress: MotionValue<number> }) {
  // Phase 1 (0→0.4): scattered → ordered rows. Phase 2 (0.6→0.85): rows compress upward.
  const rowY = index * 46 - 120;
  const x = useTransform(progress, [0.05, 0.4], [`${chip.x * 4}px`, "0px"]);
  const y = useTransform(progress, [0.05, 0.4, 0.62, 0.85], [chip.y * 3.4, rowY, rowY, rowY * 0.55 - 60]);
  const rotate = useTransform(progress, [0.05, 0.4], [chip.r, 0]);
  const opacity = useTransform(progress, [0.62, 0.85], [1, 0.25]);
  const scale = useTransform(progress, [0.62, 0.85], [1, 0.86]);
  const income = chip.amt.startsWith("+");
  return (
    <motion.div
      style={{ x, y, rotate, opacity, scale }}
      className="glass absolute left-0 right-0 top-1/2 mx-auto flex h-10 w-[min(100%,360px)] items-center justify-between rounded-xl px-4 text-sm will-change-transform"
    >
      <span className="text-muted">{chip.label}</span>
      <span className={income ? "tabular font-medium text-positive" : "tabular font-medium"}>{chip.amt}</span>
    </motion.div>
  );
}

function StoryInsight({ progress }: { progress: MotionValue<number> }) {
  const opacity = useTransform(progress, [0.7, 0.9], [0, 1]);
  const y = useTransform(progress, [0.7, 0.9], [40, 0]);
  const bar = useTransform(progress, [0.75, 0.98], ["0%", "100%"]);
  // Bars sum the fictional chips above: spent ₹2,249, received ₹5,000.
  return (
    <motion.div style={{ opacity, y }} className="glass-strong absolute inset-x-0 bottom-0 mx-auto w-[min(100%,380px)] rounded-2xl p-5">
      <p className="text-[12px] uppercase tracking-[0.14em] text-subtle">Today</p>
      <div className="mt-3 space-y-3 text-sm">
        <Row label="Received" value="₹5,000" width="100%" tone="bg-positive" progress={bar} />
        <Row label="Spent" value="₹2,249" width="45%" tone="bg-accent" progress={bar} />
      </div>
      <p className="mt-4 text-[13px] text-muted">You kept <span className="text-fg">55%</span> of today&apos;s income.</p>
    </motion.div>
  );
}

function Row({ label, value, width, tone, progress }: { label: string; value: string; width: string; tone: string; progress: MotionValue<string> }) {
  return (
    <div>
      <div className="mb-1 flex justify-between"><span className="text-muted">{label}</span><span className="tabular">{value}</span></div>
      <div className="h-1.5 overflow-hidden rounded-full bg-bg-sunken">
        <div style={{ width }} className="h-full">
          <motion.div style={{ width: progress }} className={`h-full rounded-full ${tone}`} />
        </div>
      </div>
    </div>
  );
}

/* ── Feature bento ─────────────────────────────────────────────────────────── */

type Feature = { icon: React.ReactNode; title: string; body: string; status: "live" | number; span?: string };
const FEATURES: Feature[] = [
  { icon: <AudioLines />, title: "Voice-first logging", body: "Say “150 on breakfast, 500 on petrol” and review each extracted transaction before it’s saved.", status: 4, span: "md:col-span-2" },
  { icon: <ScanLine />, title: "Receipt intelligence", body: "OCR extracts merchant, items, taxes and totals — you confirm every field.", status: 4 },
  { icon: <Bot />, title: "Financial copilot", body: "Answers grounded in your ledger. Calculations are deterministic; AI only explains.", status: 6 },
  { icon: <LineChart />, title: "Forecasts with honesty", body: "Uncertainty bands and backtests — and plain language when there isn’t enough data.", status: 6, span: "md:col-span-2" },
  { icon: <CalendarClock />, title: "Bills, EMIs & subscriptions", body: "Every upcoming obligation on one calendar, with renewal and price-change alerts.", status: 5 },
  { icon: <Network />, title: "Money map", body: "Follow each rupee from income to wallet to category to goal.", status: 7 },
  { icon: <ShieldCheck />, title: "Security centre", body: "Two-factor auth, session control, audit log, data export and deletion.", status: "live" },
];

function Features() {
  const mode = useUi((s) => s.motionMode);
  return (
    <section id="features" className="mx-auto max-w-6xl px-5 py-28">
      <div className="max-w-2xl">
        <p className="text-[12px] uppercase tracking-[0.16em] text-accent">The platform</p>
        <h2 className="mt-3 text-[clamp(1.9rem,4vw,3rem)] font-semibold tracking-[-0.03em]">One system for every rupee, dirham and dollar.</h2>
        <p className="mt-4 text-muted">FINORA is being built in public, phase by phase. Each card shows what’s live today.</p>
      </div>
      <motion.div
        variants={staggerContainer(mode, 0.06)}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, margin: "-80px" }}
        className="mt-12 grid gap-4 md:grid-cols-3"
      >
        {FEATURES.map((f) => (
          <motion.div key={f.title} variants={fadeUp(mode, 18)} className={f.span}>
            <Card className="h-full p-6">
              <div className="flex items-center justify-between">
                <span className="grid size-10 place-items-center rounded-xl bg-accent-soft text-accent [&_svg]:size-5">{f.icon}</span>
                {f.status === "live" ? <Badge tone="positive">Live</Badge> : <Badge>Phase {f.status}</Badge>}
              </div>
              <h3 className="mt-5 text-[17px] font-semibold tracking-tight">{f.title}</h3>
              <p className="mt-2 text-[14px] leading-relaxed text-muted">{f.body}</p>
            </Card>
          </motion.div>
        ))}
      </motion.div>
    </section>
  );
}

function Security() {
  const items = [
    { icon: <Fingerprint />, t: "Argon2id passwords", d: "Memory-hard hashing with timing-safe verification." },
    { icon: <Lock />, t: "Encrypted at rest", d: "Sensitive fields are encrypted with rotatable keys." },
    { icon: <KeyRound />, t: "Two-factor auth", d: "TOTP with single-use recovery codes and replay protection." },
    { icon: <ShieldCheck />, t: "Never your bank password", d: "No banking passwords, UPI PINs, CVVs or OTPs — ever." },
  ];
  return (
    <section id="security" className="mx-auto max-w-6xl px-5 py-24">
      <Card className="grid gap-10 p-8 md:grid-cols-[1fr_1.4fr] md:p-12" spotlight={false}>
        <div>
          <p className="text-[12px] uppercase tracking-[0.16em] text-accent">Security & privacy</p>
          <h2 className="mt-3 text-[clamp(1.7rem,3.4vw,2.5rem)] font-semibold tracking-[-0.03em]">Built like a bank vault, designed like a product.</h2>
          <p className="mt-4 text-muted">Your financial data is never sent to external AI services without your explicit consent.</p>
        </div>
        <div className="grid gap-5 sm:grid-cols-2">
          {items.map((i) => (
            <div key={i.t} className="flex gap-3">
              <span className="mt-0.5 text-accent [&_svg]:size-5">{i.icon}</span>
              <div>
                <h3 className="font-medium">{i.t}</h3>
                <p className="mt-1 text-[14px] text-muted">{i.d}</p>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </section>
  );
}
