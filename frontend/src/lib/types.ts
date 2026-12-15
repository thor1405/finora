export type Preferences = {
  base_currency: string;
  locale: string;
  timezone: string;
  theme: "light" | "dark" | "system";
  motion_mode: "cinematic" | "balanced" | "minimal";
  onboarding_completed: boolean;
  ai_external_processing_consent: boolean;
  dashboard_layout: { order?: string[]; hidden?: string[] } | null;
  autopilot?: Autopilot;
  notifications?: { in_app: boolean; push: boolean };
  emergency_fund_months?: number;
  fi_multiple?: number;
};

export type Autopilot = {
  enabled: boolean; daily_briefing: boolean; weekly_review: boolean; monthly_report: boolean;
  cash_shortage_alerts: boolean; allow_agent_proposals: boolean;
};

export type User = {
  id: string;
  email: string;
  full_name: string | null;
  role: "user" | "admin";
  is_demo: boolean;
  totp_enabled: boolean;
  created_at: string;
  last_login_at: string | null;
  preferences: Preferences | null;
};

export type SessionInfo = {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
};

export type AuditEntry = {
  id: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  ip_address: string | null;
  user_agent: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
};

export type Currency = { code: string; exponent: number; symbol: string; name: string };
