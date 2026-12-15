"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { Toaster } from "sonner";
import { ApiError } from "@/lib/api";
import { applyTheme, useUi } from "@/stores/ui";

function makeQueryClient() {
  return new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache(),
    defaultOptions: {
      queries: {
        retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  const theme = useUi((s) => s.theme);
  const motionMode = useUi((s) => s.motionMode);

  // Follow OS theme changes while the preference is "system".
  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = () => applyTheme("system");
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.motion = motionMode;
  }, [motionMode]);

  return (
    <QueryClientProvider client={client}>
      {/* "user" honours the OS reduced-motion setting; minimal mode forces it. */}
      <MotionConfig reducedMotion={motionMode === "minimal" ? "always" : "user"}>
        {children}
        <Toaster
          position="bottom-right"
          toastOptions={{ className: "glass-strong !bg-bg-elevated !text-fg !border-border-strong" }}
        />
      </MotionConfig>
    </QueryClientProvider>
  );
}
