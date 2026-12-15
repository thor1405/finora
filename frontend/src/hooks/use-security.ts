"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AuditEntry, Currency, SessionInfo, User } from "@/lib/types";
import { sessionKey } from "./use-session";

export const sessionsKey = ["security", "sessions"] as const;
export const auditKey = ["account", "audit"] as const;

export const useSessions = () => useQuery({ queryKey: sessionsKey, queryFn: () => api<SessionInfo[]>("/security/sessions") });
export const useAuditLog = (limit = 25) =>
  useQuery({ queryKey: [...auditKey, limit], queryFn: () => api<AuditEntry[]>(`/account/audit-log?limit=${limit}`) });
export const useCurrencies = () =>
  useQuery({ queryKey: ["meta", "currencies"], queryFn: () => api<Currency[]>("/meta/currencies"), staleTime: Infinity });

function useInvalidateSecurity() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: sessionsKey });
    qc.invalidateQueries({ queryKey: auditKey });
    qc.invalidateQueries({ queryKey: sessionKey });
  };
}

export function useRevokeSession() {
  const done = useInvalidateSecurity();
  return useMutation({ mutationFn: (id: string) => api<void>(`/security/sessions/${id}`, { method: "DELETE" }), onSuccess: done });
}

export function useRevokeOthers() {
  const done = useInvalidateSecurity();
  return useMutation({ mutationFn: () => api<{ revoked: number }>("/security/sessions/revoke-others", { method: "POST" }), onSuccess: done });
}

export function useChangePassword() {
  const done = useInvalidateSecurity();
  return useMutation({
    mutationFn: (b: { current_password: string; new_password: string }) =>
      api<{ other_sessions_revoked: number }>("/account/password", { method: "POST", json: b }),
    onSuccess: done,
  });
}

export function useTotpSetup() {
  return useMutation({ mutationFn: () => api<{ secret: string; provisioning_uri: string }>("/security/2fa/setup", { method: "POST" }) });
}

export function useTotpConfirm() {
  const done = useInvalidateSecurity();
  return useMutation({
    mutationFn: (code: string) => api<{ recovery_codes: string[] }>("/security/2fa/confirm", { method: "POST", json: { code } }),
    onSuccess: done,
  });
}

export function useTotpDisable() {
  const done = useInvalidateSecurity();
  return useMutation({
    mutationFn: (b: { password: string; totp_code?: string }) => api<void>("/security/2fa/disable", { method: "POST", json: b }),
    onSuccess: done,
  });
}

export function useRegenerateCodes() {
  const done = useInvalidateSecurity();
  return useMutation({
    mutationFn: (b: { password: string; totp_code?: string }) =>
      api<{ recovery_codes: string[] }>("/security/2fa/recovery-codes", { method: "POST", json: b }),
    onSuccess: done,
  });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { full_name: string | null }) => api<User>("/account/profile", { method: "PATCH", json: b }),
    onSuccess: (u) => qc.setQueryData(sessionKey, u),
  });
}

export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { password: string; totp_code?: string; confirm: string }) => api<void>("/account", { method: "DELETE", json: b }),
    onSuccess: () => {
      qc.clear();
      qc.setQueryData(sessionKey, null);
    },
  });
}
