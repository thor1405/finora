"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { Preferences, User } from "@/lib/types";
import { useUi } from "@/stores/ui";
import { gateUntilHydrated, useHydrated } from "./use-hydrated";

export const sessionKey = ["session", "me"] as const;

export function useSession() {
  const hydrated = useHydrated();
  const query = useQuery<User | null>({
    queryKey: sessionKey,
    queryFn: async () => {
      try {
        return await api<User>("/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
  });
  return gateUntilHydrated(query, hydrated);
}

export type LoginInput = { email: string; password: string; totp_code?: string; recovery_code?: string };
export type RegisterInput = { email: string; password: string; full_name?: string };

function useSyncPreferences() {
  const { setTheme, setMotionMode } = useUi.getState();
  return (prefs: Preferences | null | undefined) => {
    if (!prefs) return;
    setTheme(prefs.theme);
    setMotionMode(prefs.motion_mode);
  };
}

export function useLogin() {
  const qc = useQueryClient();
  const sync = useSyncPreferences();
  return useMutation({
    mutationFn: (input: LoginInput) => api<User>("/auth/login", { method: "POST", json: input }),
    onSuccess: (user) => {
      qc.setQueryData(sessionKey, user);
      sync(user.preferences);
    },
  });
}

export function useRegister() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: RegisterInput) => api<User>("/auth/register", { method: "POST", json: input }),
    onSuccess: (user) => qc.setQueryData(sessionKey, user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  const router = useRouter();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSettled: () => {
      // Drop every cached query: no financial data may survive a sign-out.
      qc.clear();
      qc.setQueryData(sessionKey, null);
      router.replace("/login");
    },
  });
}

export function useUpdatePreferences() {
  const qc = useQueryClient();
  const sync = useSyncPreferences();
  return useMutation({
    mutationFn: (patch: Partial<Preferences>) => api<Preferences>("/account/preferences", { method: "PATCH", json: patch }),
    onSuccess: (prefs) => {
      qc.setQueryData<User | null>(sessionKey, (u) => (u ? { ...u, preferences: prefs } : u));
      sync(prefs);
    },
  });
}
