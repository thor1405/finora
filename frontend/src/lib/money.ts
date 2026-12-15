/**
 * Money display helpers. The API always sends integer minor units plus an
 * ISO-4217 code; we never do arithmetic on floats in the client. Conversion to
 * a display string goes through string manipulation + Intl, not division.
 */

export const CURRENCY_EXPONENTS: Record<string, number> = {
  INR: 2, USD: 2, EUR: 2, GBP: 2, AED: 2, KWD: 3, BHD: 3, OMR: 3,
  SAR: 2, QAR: 2, SGD: 2, AUD: 2, CAD: 2, CHF: 2, JPY: 0, CNY: 2,
};

export function minorToDecimalString(minor: number | bigint, currency: string): string {
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  const value = BigInt(minor);
  const negative = value < BigInt(0);
  const digits = (negative ? -value : value).toString().padStart(exp + 1, "0");
  const whole = exp === 0 ? digits : digits.slice(0, -exp);
  const frac = exp === 0 ? "" : `.${digits.slice(-exp)}`;
  return `${negative ? "-" : ""}${whole}${frac}`;
}

export function formatMoney(
  minor: number | bigint,
  currency: string,
  { locale = "en-IN", compact = false, signDisplay = "auto" as Intl.NumberFormatOptions["signDisplay"] } = {},
): string {
  const exp = CURRENCY_EXPONENTS[currency] ?? 2;
  // Intl accepts decimal strings ("1234.56") exactly, avoiding float rounding.
  const fmt = new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    notation: compact ? "compact" : "standard",
    minimumFractionDigits: compact ? 0 : exp,
    maximumFractionDigits: compact ? 1 : exp,
    signDisplay,
  });
  return fmt.format(minorToDecimalString(minor, currency) as unknown as number);
}
