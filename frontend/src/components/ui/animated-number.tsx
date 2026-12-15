"use client";

import { animate, useInView, useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

/**
 * Counts up to `value`. The final rendered text is always produced by `format`
 * from the exact target value, so animation never displays a wrong final figure.
 * Intermediate frames are visual only and hidden from assistive tech.
 */
export function AnimatedNumber({
  value,
  format,
  className,
  durationSec = 1.1,
}: {
  value: number;
  format: (n: number) => string;
  className?: string;
  durationSec?: number;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(0);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();

  useEffect(() => {
    const el = ref.current;
    if (!el || !inView) return;
    if (reduce) {
      el.textContent = format(value);
      prev.current = value;
      return;
    }
    const controls = animate(prev.current, value, {
      duration: durationSec,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => {
        el.textContent = format(Math.round(v));
      },
      onComplete: () => {
        el.textContent = format(value);
      },
    });
    prev.current = value;
    return () => controls.stop();
  }, [value, inView, reduce, format, durationSec]);

  return (
    <>
      <span ref={ref} aria-hidden="true" className={className} data-figure>
        {format(value)}
      </span>
      <span className="sr-only">{format(value)}</span>
    </>
  );
}
