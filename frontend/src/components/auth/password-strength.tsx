"use client";

import { motion } from "motion/react";
import { spring } from "@/lib/motion";

/**
 * Length-first strength hint (mirrors the server policy: NIST-style, no forced
 * symbol rules). Purely advisory: the API is the source of truth.
 */
export function passwordScore(pw: string, minLength: number): { score: 0 | 1 | 2 | 3 | 4; label: string } {
  if (!pw) return { score: 0, label: "" };
  if (pw.length < minLength) return { score: 1, label: `${minLength - pw.length} more character${minLength - pw.length === 1 ? "" : "s"}` };
  const variety = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/, /\s/].filter((r) => r.test(pw)).length;
  if (pw.length >= 20 || (pw.length >= 16 && variety >= 2)) return { score: 4, label: "Excellent" };
  if (pw.length >= 14 || variety >= 3) return { score: 3, label: "Strong" };
  return { score: 2, label: "Good" };
}

const TONES = ["bg-border", "bg-negative", "bg-warning", "bg-accent", "bg-positive"];

export function PasswordStrength({ password, minLength }: { password: string; minLength: number }) {
  const { score, label } = passwordScore(password, minLength);
  return (
    <div className="space-y-1.5" aria-live="polite">
      <div className="flex gap-1">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-1 flex-1 overflow-hidden rounded-full bg-bg-sunken">
            <motion.div className={`h-full ${TONES[score]}`} initial={false} animate={{ width: score >= i ? "100%" : "0%" }} transition={spring.smooth} />
          </div>
        ))}
      </div>
      <p className="text-[12px] text-subtle">{label || "Use a passphrase: several words are easy to remember and hard to guess."}</p>
    </div>
  );
}
