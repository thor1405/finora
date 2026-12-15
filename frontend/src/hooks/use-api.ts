"use client";

import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, ApiError } from "@/lib/api";
import type { Category, WalletSummary } from "@/lib/finance";
import { gateUntilHydrated, useHydrated } from "./use-hydrated";
import { useSession } from "./use-session";

/** GET a resource; the key is the path plus any params so caches never mix users or filters. */
export function useApi<T>(path: string | null, options: { staleTime?: number; enabled?: boolean } = {}) {
  const hydrated = useHydrated();
  const query = useQuery<T>({
    queryKey: ["api", path],
    queryFn: () => api<T>(path as string),
    enabled: path !== null && (options.enabled ?? true),
    staleTime: options.staleTime ?? 20_000,
  });
  return gateUntilHydrated(query, hydrated);
}

type MutateOptions<T> = {
  /** Path prefixes whose cached GETs should be refreshed afterwards. */
  invalidate?: string[];
  success?: string | ((data: T) => string | undefined);
  onSuccess?: (data: T) => void;
  /** Strip routing-only fields (like an id used in the path) before sending. */
  body?: (input: never) => unknown;
};

export function useApiMutation<TBody = unknown, T = unknown>(
  method: "POST" | "PATCH" | "DELETE" | "PUT",
  path: string | ((body: TBody) => string),
  opts: MutateOptions<T> = {},
) {
  const qc = useQueryClient();
  return useMutation<T, ApiError, TBody>({
    mutationFn: (body: TBody) => {
      const p = typeof path === "function" ? path(body) : path;
      const json = opts.body ? opts.body(body as never) : body;
      return api<T>(p, { method, json: method === "DELETE" || json === undefined ? undefined : json });
    },
    onSuccess: (data) => {
      invalidatePrefixes(qc, opts.invalidate ?? []);
      const msg = typeof opts.success === "function" ? opts.success(data) : opts.success;
      if (msg) toast.success(msg);
      opts.onSuccess?.(data);
    },
    onError: (e) => toast.error(e.message),
  });
}

export function invalidatePrefixes(qc: ReturnType<typeof useQueryClient>, prefixes: string[]) {
  if (!prefixes.length) return;
  qc.invalidateQueries({
    predicate: (q) => {
      const key = q.queryKey as QueryKey;
      return key[0] === "api" && typeof key[1] === "string" && prefixes.some((p) => (key[1] as string).startsWith(p));
    },
  });
}

/** Everything that depends on the ledger. Use after any write that changes balances or spending. */
export const LEDGER_DEPENDENTS = [
  "/transactions", "/wallets", "/dashboard", "/analytics", "/budgets", "/goals", "/forecast", "/health-score", "/insights",
  "/simulate", "/calendar", "/subscriptions", "/debts", "/achievements", "/reports", "/notifications", "/briefing",
];

export function useWallets() {
  return useApi<WalletSummary>("/wallets");
}

export function useCategories() {
  return useApi<Category[]>("/categories", { staleTime: 60_000 });
}

export function useBaseCurrency(): string {
  const { data } = useSession();
  return data?.preferences?.base_currency ?? "INR";
}

export async function upload<T>(path: string, form: FormData): Promise<T> {
  const csrf = document.cookie.split("; ").find((c) => c.startsWith("finora_csrf="))?.slice(12);
  const res = await fetch(`/api/v1${path}`, {
    method: "POST", body: form, credentials: "same-origin",
    headers: csrf ? { "X-CSRF-Token": decodeURIComponent(csrf), Accept: "application/json" } : { Accept: "application/json" },
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) throw new ApiError(res.status, data?.error ?? { code: `http_${res.status}`, message: "Upload failed." });
  return data as T;
}

/** Body transform for routes whose id goes in the path: sends everything except `id`. */
export function omitId<T extends { id: string }>(input: T): Omit<T, "id"> {
  const rest: Record<string, unknown> = { ...input };
  delete rest.id;
  return rest as Omit<T, "id">;
}
