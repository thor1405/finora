"use client";

import { AnimatePresence, motion } from "motion/react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Logo } from "@/components/brand/logo";
import { NAV, type NavItem } from "@/lib/navigation";
import { spring } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

export function Sidebar({ mobile, onNavigate }: { mobile?: boolean; onNavigate?: () => void }) {
  const collapsedPref = useUi((s) => s.sidebarCollapsed);
  const toggle = useUi((s) => s.toggleSidebar);
  const collapsed = !mobile && collapsedPref;
  const pathname = usePathname();

  return (
    <motion.aside
      initial={false}
      animate={{ width: mobile ? 280 : collapsed ? 76 : 256 }}
      transition={spring.smooth}
      className="glass flex h-full flex-col overflow-hidden rounded-[var(--radius-xl)]"
      aria-label="Main navigation"
    >
      <div className="flex h-16 shrink-0 items-center justify-between px-4">
        <Link href="/dashboard" onClick={onNavigate} aria-label="Dashboard"><Logo compact={collapsed} /></Link>
        {!mobile && !collapsed && (
          <button onClick={toggle} className="grid size-8 place-items-center rounded-lg text-subtle hover:bg-accent-soft hover:text-fg" aria-label="Collapse sidebar">
            <PanelLeftClose className="size-4" />
          </button>
        )}
      </div>
      {collapsed && (
        <button onClick={toggle} className="mx-auto mb-2 grid size-9 place-items-center rounded-lg text-subtle hover:bg-accent-soft hover:text-fg" aria-label="Expand sidebar">
          <PanelLeftOpen className="size-4" />
        </button>
      )}
      <nav className="flex-1 space-y-5 overflow-y-auto overflow-x-hidden px-3 pb-6 [scrollbar-width:thin]">
        {NAV.map((section) => (
          <div key={section.title}>
            <AnimatePresence initial={false}>
              {!collapsed && (
                <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mb-1.5 px-3 text-[11px] font-medium uppercase tracking-[0.14em] text-subtle">
                  {section.title}
                </motion.p>
              )}
            </AnimatePresence>
            <ul className="space-y-0.5">
              {section.items.map((item) => (
                <li key={item.href}>
                  <NavLink item={item} active={pathname === item.href || pathname.startsWith(`${item.href}/`)} collapsed={collapsed} onNavigate={onNavigate} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </motion.aside>
  );
}

function NavLink({ item, active, collapsed, onNavigate }: { item: NavItem; active: boolean; collapsed: boolean; onNavigate?: () => void }) {
  const Icon = item.icon;
  const content = (
    <>
      {active && <motion.span layoutId="nav-active" transition={spring.smooth} className="absolute inset-0 rounded-[var(--radius-md)] bg-accent-soft ring-1 ring-[color-mix(in_oklch,var(--accent)_25%,transparent)]" />}
      <Icon className={cn("relative size-[18px] shrink-0", active ? "text-accent" : "")} />
      {!collapsed && (
        <span className="relative flex min-w-0 flex-1 items-center justify-between gap-2">
          <span className="truncate">{item.label}</span>
        </span>
      )}
    </>
  );
  const cls = cn(
    "relative flex h-9 items-center gap-3 rounded-[var(--radius-md)] px-3 text-[14px] transition-colors",
    collapsed && "justify-center px-0",
    active ? "text-fg" : "text-muted hover:bg-accent-soft/60 hover:text-fg",
  );
  return (
    <Link href={item.href} onClick={onNavigate} className={cls} aria-current={active ? "page" : undefined} title={collapsed ? item.label : undefined}>
      {content}
    </Link>
  );
}
