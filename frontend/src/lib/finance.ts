/** Shapes returned by the FINORA ledger/planning API. Amounts are integer minor units. */

export type Wallet = {
  id: string; name: string; kind: string; currency: string; balance_minor: number; base_balance_minor: number | null;
  estimated: boolean; color: string | null; credit_limit_minor: number | null; last_reconciled: { date: string; balance_minor: number } | null;
};
export type WalletSummary = {
  base_currency: string; wallets: Wallet[]; total_minor: number; assets_minor: number; liabilities_minor: number;
  estimated: boolean; unconverted_wallets: string[];
};
export type Category = {
  id: string; name: string; kind: "expense" | "income"; group: string; icon: string; parent_id: string | null;
  keywords: string[]; tax_deductible: boolean; system: boolean;
};
export type Posting = {
  wallet_id: string; amount_minor: number; currency: string; base_currency: string; base_amount_minor: number | null;
  fx_rate: string | null; fx_estimated: boolean;
};
export type Txn = {
  id: string; kind: "expense" | "income" | "transfer" | "refund" | "adjustment"; date: string; time: string | null;
  amount_minor: number; currency: string; wallet_id: string; to_wallet_id: string | null; postings: Posting[];
  category_id: string | null; description: string; merchant: string | null; payment_method: string | null; tags: string[];
  notes: string | null; refund_of: string | null; impulse: boolean; mood: string | null; source: string; version: number;
  attachments: string[]; items: { name: string; quantity: number; amount_minor: number }[];
  possible_duplicates?: { id: string; date: string; description: string; amount_minor: number }[]; replayed?: boolean;
};
export type TxnInput = Partial<Omit<Txn, "id" | "postings" | "version" | "source">> & {
  kind: Txn["kind"]; amount_minor: number; wallet_id: string; date: string; idempotency_key?: string;
  allow_duplicate?: boolean; direction?: "increase" | "decrease"; to_amount_minor?: number;
};

export const WALLET_KINDS = [
  ["cash", "Cash"], ["bank", "Bank account"], ["upi", "UPI"], ["savings", "Savings"], ["credit_card", "Credit card"],
  ["debit_card", "Debit card"], ["digital_wallet", "Digital wallet"], ["foreign_currency", "Foreign currency"],
  ["loan", "Loan"], ["investment", "Investment"],
] as const;
export const PAYMENT_METHODS = [
  ["cash", "Cash"], ["upi", "UPI"], ["debit_card", "Debit card"], ["credit_card", "Credit card"], ["net_banking", "Net banking"],
  ["wallet", "Wallet"], ["cheque", "Cheque"], ["bank_transfer", "Bank transfer"], ["other", "Other"],
] as const;

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function monthIso(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

/** Parse user-typed decimal text into minor units without floats. Returns null when invalid. */
export function parseMoneyInput(text: string, exponent = 2): number | null {
  const clean = text.replace(/[,\s₹$€£]/g, "");
  if (!/^\d+(\.\d+)?$/.test(clean)) return null;
  const [whole, frac = ""] = clean.split(".");
  if (frac.length > exponent) return null;
  const minor = Number(whole + frac.padEnd(exponent, "0"));
  return Number.isSafeInteger(minor) ? minor : null;
}

export function newIdempotencyKey(prefix = "web"): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

/** Like parseMoneyInput but allows a leading minus sign. */
export function parseSignedMoney(text: string, exponent = 2): number | null {
  const t = text.trim();
  const neg = t.startsWith("-");
  const v = parseMoneyInput(neg ? t.slice(1) : t, exponent);
  return v === null ? null : neg ? -v : v;
}

export const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD", "CAD", "JPY", "CHF", "SAR", "QAR", "KWD", "BHD", "OMR", "CNY"];
