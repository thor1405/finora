"use client";

import { AnimatePresence, motion } from "motion/react";
import { LogOut, Menu, Search } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { AmbientBackground } from "@/components/visuals/ambient-background";
import { useLogout, useSession } from "@/hooks/use-session";
import { spring } from "@/lib/motion";
import { useUi } from "@/stores/ui";
import { OfflineQueueBanner } from "@/components/finance/offline-banner";
import { CommandPalette } from "./command-palette";
import { Sidebar } from "./sidebar";

export function AppShell({ children }: { children: ReactNode }) {
  const { data: user, isPending, isError, refetch } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  // The drawer remembers the route it was opened on, so navigating closes it
  // without an effect.
  const [drawerPath, setDrawerPath] = useState<string | null>(null);
  const drawer = drawerPath === pathname;
  const setDrawer = (open: boolean) => setDrawerPath(open ? pathname : null);

  // Client guard: the proxy only checks cookie presence; this reacts to the
  // API's verdict (expired / revoked sessions).
  // App-shell caching for installs/offline use (production only, so dev reloads stay fresh).
  useEffect(() => {
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined);
    }
  }, []);

  useEffect(() => {
    if (!isPending && user === null) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (user && user.preferences && !user.preferences.onboarding_completed) router.replace("/onboarding");
  }, [isPending, user, router, pathname]);

  if (isError) {
    return (
      <div className="grid min-h-dvh place-items-center p-6 text-center">
        <div>
          <p className="text-lg font-medium">We couldn&apos;t reach FINORA.</p>
          <p className="mt-1 text-muted">Check that the API is running, then try again.</p>
          <Button className="mt-5" onClick={() => refetch()}>Retry</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="relative flex min-h-dvh gap-3 p-3">
      <AmbientBackground interactive={false} />
      <div className="sticky top-3 hidden h-[calc(100dvh-1.5rem)] lg:block">
        <Sidebar />
      </div>

      <AnimatePresence>
        {drawer && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-black/40 backdrop-blur-sm lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setDrawer(false)} />
            <motion.div className="fixed inset-y-3 left-3 z-50 lg:hidden" initial={{ x: -320 }} animate={{ x: 0 }} exit={{ x: -320 }} transition={spring.smooth}>
              <Sidebar mobile onNavigate={() => setDrawer(false)} />
            </motion.div>
          </>
        )}
      </AnimatePresence>

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setDrawer(true)} name={user?.full_name ?? user?.email} />
        <main id="main" className="flex-1 px-1 pb-10 pt-4 sm:px-3">
          {user?.is_demo && (
            <p role="note" className="mb-4 rounded-[var(--radius-md)] border border-violet/40 bg-[color-mix(in_oklch,var(--violet)_10%,transparent)] px-4 py-2 text-[13px]">
              <b>Demo account.</b> Everything here is fictional sample data marked “(demo)” — it isn&apos;t anyone&apos;s real finances.
            </p>
          )}
          <OfflineQueueBanner />
          {children}
        </main>
      </div>
      <CommandPalette />
    </div>
  );
}

function TopBar({ onMenu, name }: { onMenu: () => void; name?: string | null }) {
  const setOpen = useUi((s) => s.setCommandOpen);
  const logout = useLogout();
  const initials = (name ?? "?").split(/[\s@.]/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("");
  return (
    <header className="glass sticky top-3 z-30 flex h-14 items-center gap-3 rounded-[var(--radius-xl)] px-3">
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu} aria-label="Open navigation"><Menu /></Button>
      <button
        onClick={() => setOpen(true)}
        className="flex h-9 flex-1 items-center gap-2 rounded-[var(--radius-md)] border border-border bg-bg-sunken/50 px-3 text-left text-[14px] text-subtle transition-colors hover:border-border-strong sm:max-w-sm"
        aria-label="Open command palette"
      >
        <Search className="size-4" />
        <span className="flex-1 truncate">Search or jump to…</span>
        <kbd className="hidden rounded border border-border px-1.5 text-[11px] sm:inline">Ctrl K</kbd>
      </button>
      <div className="ml-auto flex items-center gap-2">
        <span className="grid size-9 place-items-center rounded-full bg-accent-soft text-[13px] font-semibold text-accent" title={name ?? undefined} aria-hidden="true">
          {initials}
        </span>
        <Button variant="ghost" size="icon" onClick={() => logout.mutate()} aria-label="Sign out" loading={logout.isPending}>
          {!logout.isPending && <LogOut />}
        </Button>
      </div>
    </header>
  );
}
