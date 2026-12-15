"use client";

import { Command } from "cmdk";
import { Dialog } from "radix-ui";
import { AnimatePresence, motion } from "motion/react";
import { LogOut, Monitor, Moon, Search, Sun, Zap } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useUpdatePreferences } from "@/hooks/use-session";
import { NAV } from "@/lib/navigation";
import { spring } from "@/lib/motion";
import { useUi } from "@/stores/ui";

export function CommandPalette() {
  const open = useUi((s) => s.commandOpen);
  const setOpen = useUi((s) => s.setCommandOpen);
  const router = useRouter();
  const logout = useLogout();
  const updatePrefs = useUpdatePreferences();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(!useUi.getState().commandOpen);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);

  const run = (fn: () => void) => () => {
    setOpen(false);
    fn();
  };

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount>
              <motion.div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
            </Dialog.Overlay>
            <Dialog.Content asChild forceMount aria-describedby={undefined}>
              <motion.div
                initial={{ opacity: 0, scale: 0.96, y: -8 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.97, y: -6 }}
                transition={spring.snappy}
                className="glass-strong fixed left-1/2 top-[14vh] z-50 w-[min(92vw,620px)] -translate-x-1/2 overflow-hidden rounded-[var(--radius-xl)] shadow-2xl"
              >
                <Dialog.Title className="sr-only">Command palette</Dialog.Title>
                <Command loop className="[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-[0.14em] [&_[cmdk-group-heading]]:text-subtle">
                  <div className="flex items-center gap-3 border-b border-border px-4">
                    <Search className="size-4 text-subtle" />
                    <Command.Input autoFocus placeholder="Search pages and actions…" className="h-14 w-full bg-transparent text-[15px] outline-none placeholder:text-subtle" />
                    <kbd className="rounded border border-border px-1.5 text-[11px] text-subtle">Esc</kbd>
                  </div>
                  <Command.List className="max-h-[52vh] overflow-y-auto p-2">
                    <Command.Empty className="px-3 py-8 text-center text-[14px] text-muted">No results.</Command.Empty>
                    {NAV.map((section) => (
                      <Command.Group key={section.title} heading={section.title}>
                        {section.items.map((item) => (
                          <Item
                            key={item.href}
                            value={`${item.label} ${(item.keywords ?? []).join(" ")}`}
                            onSelect={run(() => router.push(item.href))}
                            icon={<item.icon />}
                            label={item.label}
                          />
                        ))}
                      </Command.Group>
                    ))}
                    <Command.Group heading="Appearance">
                      <Item value="theme dark" icon={<Moon />} label="Dark theme" onSelect={run(() => updatePrefs.mutate({ theme: "dark" }))} />
                      <Item value="theme light" icon={<Sun />} label="Light theme" onSelect={run(() => updatePrefs.mutate({ theme: "light" }))} />
                      <Item value="theme system" icon={<Monitor />} label="Match system theme" onSelect={run(() => updatePrefs.mutate({ theme: "system" }))} />
                      {(["cinematic", "balanced", "minimal"] as const).map((m) => (
                        <Item key={m} value={`motion animation ${m}`} icon={<Zap />} label={`Motion: ${m}`} onSelect={run(() => updatePrefs.mutate({ motion_mode: m }))} />
                      ))}
                    </Command.Group>
                    <Command.Group heading="Account">
                      <Item value="sign out logout" icon={<LogOut />} label="Sign out" onSelect={run(() => logout.mutate())} />
                    </Command.Group>
                  </Command.List>
                </Command>
              </motion.div>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}

function Item({ value, icon, label, hint, onSelect, disabled }: { value: string; icon: React.ReactNode; label: string; hint?: string; onSelect: () => void; disabled?: boolean }) {
  return (
    <Command.Item
      value={value}
      disabled={disabled}
      onSelect={onSelect}
      className="flex h-10 cursor-pointer items-center gap-3 rounded-lg px-3 text-[14px] text-muted data-[disabled=true]:cursor-not-allowed data-[disabled=true]:opacity-45 data-[selected=true]:bg-accent-soft data-[selected=true]:text-fg [&_svg]:size-4"
    >
      {icon}
      <span className="flex-1">{label}</span>
      {hint && <span className="text-[11px] text-subtle">{hint}</span>}
    </Command.Item>
  );
}
