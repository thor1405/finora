"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { MotionMode } from "@/lib/motion";

export type ThemePreference = "light" | "dark" | "system";

type UiState = {
  sidebarCollapsed: boolean;
  commandOpen: boolean;
  theme: ThemePreference;
  motionMode: MotionMode;
  toggleSidebar: () => void;
  setSidebarCollapsed: (v: boolean) => void;
  setCommandOpen: (v: boolean) => void;
  setTheme: (t: ThemePreference) => void;
  setMotionMode: (m: MotionMode) => void;
};

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      commandOpen: false,
      theme: "system",
      motionMode: "balanced",
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setSidebarCollapsed: (v) => set({ sidebarCollapsed: v }),
      setCommandOpen: (v) => set({ commandOpen: v }),
      setTheme: (theme) => {
        applyTheme(theme);
        set({ theme });
      },
      setMotionMode: (motionMode) => {
        if (typeof document !== "undefined") document.documentElement.dataset.motion = motionMode;
        set({ motionMode });
      },
    }),
    {
      name: "finora-ui",
      partialize: (s) => ({ sidebarCollapsed: s.sidebarCollapsed, theme: s.theme, motionMode: s.motionMode }),
    },
  ),
);

export function resolveTheme(theme: ThemePreference): "light" | "dark" {
  if (theme !== "system") return theme;
  if (typeof window === "undefined") return "dark";
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function applyTheme(theme: ThemePreference) {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = resolveTheme(theme);
}

/**
 * Runs synchronously in <head> before first paint (see InlineScript) so the
 * stored theme and motion mode never flash. Keep it tiny and dependency-free.
 */
export const BOOT_SCRIPT = `(function(){try{var s=JSON.parse(localStorage.getItem('finora-ui')||'{}').state||{};var t=s.theme||'system';if(t==='system'){t=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark'}var d=document.documentElement;d.dataset.theme=t;d.dataset.motion=s.motionMode||'balanced'}catch(e){document.documentElement.dataset.theme='dark'}})();`;
