"use client";

import { useSyncExternalStore } from "react";

const noopSubscribe = () => () => {};

/**
 * False during server rendering and hydration, true afterwards. Query data that
 * arrives while part of the tree is still hydrating must not be rendered until
 * then, or the client output differs from the server HTML (hydration mismatch).
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(noopSubscribe, () => true, () => false);
}

/** Hides query data until hydration has finished, so the first client render matches the server. */
export function gateUntilHydrated<Q extends { data: unknown; isPending: boolean }>(query: Q, hydrated: boolean): Q {
  return hydrated ? query : ({ ...query, data: undefined, isPending: true } as Q);
}
