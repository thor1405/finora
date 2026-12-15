import {
  AudioLines, BarChart3, Bell, Bot, Brain, CalendarDays, CreditCard, FileText, Gauge, Goal,
  HandCoins, LayoutDashboard, Network, PiggyBank, Receipt, Repeat, ScanLine, Settings,
  ShieldCheck, Sparkles, Users, Wallet, Workflow, type LucideIcon,
} from "lucide-react";

export type NavItem = {
  label: string;
  href: string;
  icon: LucideIcon;
  keywords?: string[];
};

export type NavSection = { title: string; items: NavItem[] };

export const NAV: NavSection[] = [
  {
    title: "Overview",
    items: [
      { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard, keywords: ["home", "overview"] },
      { label: "Analytics", href: "/analytics", icon: BarChart3, keywords: ["charts", "reports"] },
      { label: "Copilot", href: "/copilot", icon: Bot, keywords: ["ai", "assistant", "chat"] },
    ],
  },
  {
    title: "Money",
    items: [
      { label: "Transactions", href: "/transactions", icon: Receipt, keywords: ["ledger", "expenses", "income"] },
      { label: "Wallets", href: "/wallets", icon: Wallet, keywords: ["accounts", "bank", "cash", "upi"] },
      { label: "Budgets", href: "/budgets", icon: Gauge },
      { label: "Goals", href: "/goals", icon: Goal, keywords: ["savings"] },
      { label: "Subscriptions", href: "/subscriptions", icon: Repeat },
      { label: "Debts & EMIs", href: "/debts", icon: CreditCard, keywords: ["loan", "emi"] },
      { label: "Calendar", href: "/calendar", icon: CalendarDays },
    ],
  },
  {
    title: "Capture",
    items: [
      { label: "Voice", href: "/voice", icon: AudioLines, keywords: ["speak", "microphone"] },
      { label: "Receipts", href: "/receipts", icon: ScanLine, keywords: ["ocr", "scan"] },
    ],
  },
  {
    title: "Intelligence",
    items: [
      { label: "Digital twin", href: "/twin", icon: Brain, keywords: ["future", "simulation", "time machine", "stress test"] },
      { label: "Money map", href: "/money-map", icon: Network, keywords: ["sankey", "flow"] },
      { label: "Insights lab", href: "/insights", icon: Sparkles, keywords: ["leaks", "inflation", "behaviour", "affordability"] },
      { label: "Agents & rules", href: "/agents", icon: Workflow, keywords: ["autopilot", "automation"] },
    ],
  },
  {
    title: "Records",
    items: [
      { label: "Reports", href: "/reports", icon: FileText, keywords: ["pdf", "export"] },
      { label: "Document vault", href: "/vault", icon: PiggyBank },
      { label: "Shared expenses", href: "/shared", icon: Users, keywords: ["split", "group"] },
      { label: "Notifications", href: "/notifications", icon: Bell },
    ],
  },
  {
    title: "Account",
    items: [
      { label: "Settings", href: "/settings", icon: Settings, keywords: ["preferences", "theme", "currency", "motion"] },
      { label: "Security", href: "/security", icon: ShieldCheck, keywords: ["2fa", "password", "sessions", "export", "delete"] },
      { label: "Help", href: "/help", icon: HandCoins },
    ],
  },
];

export const LIVE_ITEMS = NAV.flatMap((s) => s.items);
