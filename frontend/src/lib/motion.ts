/**
 * Central motion system. Every animated component imports its timings from
 * here so the whole product moves with one rhythm, and so the three motion
 * modes (cinematic / balanced / minimal) and reduced-motion apply everywhere.
 */
import type { Transition, Variants } from "motion/react";

export type MotionMode = "cinematic" | "balanced" | "minimal";

export const duration = {
  instant: 0.08,
  fast: 0.16,
  base: 0.26,
  slow: 0.42,
  cinematic: 0.9,
} as const;

export const ease = {
  outExpo: [0.16, 1, 0.3, 1],
  inOutQuint: [0.83, 0, 0.17, 1],
  standard: [0.2, 0, 0, 1],
} as const;

export const spring = {
  /** Buttons, toggles: crisp with a hint of overshoot. */
  snappy: { type: "spring", stiffness: 520, damping: 34, mass: 0.7 },
  /** Cards, panels, layout changes. */
  smooth: { type: "spring", stiffness: 260, damping: 32, mass: 1 },
  /** Large surfaces, page-level elements. */
  gentle: { type: "spring", stiffness: 140, damping: 26, mass: 1.1 },
  /** Number counters. */
  counter: { type: "spring", stiffness: 90, damping: 22, mass: 1 },
} as const satisfies Record<string, Transition>;

export const stagger = { tight: 0.03, base: 0.05, relaxed: 0.08 } as const;

/** Scales durations / disables flourishes per motion mode. */
export function modeScale(mode: MotionMode): number {
  return mode === "cinematic" ? 1.15 : mode === "balanced" ? 1 : 0.4;
}

export function fadeUp(mode: MotionMode = "balanced", distance = 12): Variants {
  const d = mode === "minimal" ? 0 : distance;
  return {
    hidden: { opacity: 0, y: d, filter: mode === "cinematic" ? "blur(6px)" : "blur(0px)" },
    show: {
      opacity: 1,
      y: 0,
      filter: "blur(0px)",
      transition: { duration: duration.slow * modeScale(mode), ease: ease.outExpo },
    },
  };
}

export function staggerContainer(mode: MotionMode = "balanced", each: number = stagger.base): Variants {
  return {
    hidden: {},
    show: { transition: { staggerChildren: mode === "minimal" ? 0 : each, delayChildren: 0.02 } },
  };
}
