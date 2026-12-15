"use client";

/**
 * Offline queue for new transactions. Each entry carries an idempotency key, so
 * replaying it after a flaky connection can never create a duplicate: the server
 * returns the existing transaction instead. Stored in IndexedDB on this device only.
 */

import { del, get, set } from "idb-keyval";
import { api, ApiError } from "./api";
import type { TxnInput } from "./finance";

const KEY = "finora:offline-queue:v1";
export type Queued = { key: string; body: TxnInput; queued_at: string; error?: string };

type Listener = (items: Queued[]) => void;
const listeners = new Set<Listener>();

export async function readQueue(): Promise<Queued[]> {
  return ((await get(KEY)) as Queued[] | undefined) ?? [];
}

async function write(items: Queued[]) {
  if (items.length) await set(KEY, items);
  else await del(KEY);
  listeners.forEach((l) => l(items));
}

export function subscribeQueue(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export async function enqueue(body: TxnInput): Promise<void> {
  const items = await readQueue();
  const key = body.idempotency_key ?? `offline-${crypto.randomUUID()}`;
  items.push({ key, body: { ...body, idempotency_key: key }, queued_at: new Date().toISOString() });
  await write(items);
}

export async function discard(key: string): Promise<void> {
  await write((await readQueue()).filter((q) => q.key !== key));
}

let flushing = false;
/** Sends queued items in order. Network failures stop the flush; validation errors stay visible for the user to fix or discard. */
export async function flushQueue(): Promise<{ sent: number; failed: number }> {
  if (flushing) return { sent: 0, failed: 0 };
  flushing = true;
  let sent = 0;
  let failed = 0;
  try {
    const items = await readQueue();
    const remaining: Queued[] = [];
    for (let i = 0; i < items.length; i++) {
      const q = items[i];
      try {
        await api("/transactions", { method: "POST", json: { ...q.body, allow_duplicate: true } });
        sent++;
      } catch (e) {
        if (e instanceof ApiError && (e.status === 0 || e.status >= 500 || e.status === 401)) {
          remaining.push(...items.slice(i));
          break;
        }
        failed++;
        remaining.push({ ...q, error: e instanceof Error ? e.message : "Rejected by the server." });
      }
    }
    await write(remaining);
  } finally {
    flushing = false;
  }
  return { sent, failed };
}
