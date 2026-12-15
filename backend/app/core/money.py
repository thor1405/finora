"""Money primitives.

FINORA never uses floating point for money. Amounts are stored as integer
*minor units* (paise, cents, fils) alongside an ISO-4217 currency code. The
number of minor units differs per currency (KWD has 3, JPY has 0), so the
exponent always comes from :data:`SUPPORTED_CURRENCIES`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation


@dataclass(frozen=True)
class Currency:
    code: str
    exponent: int  # number of minor-unit digits
    symbol: str
    name: str


SUPPORTED_CURRENCIES: dict[str, Currency] = {
    c.code: c
    for c in (
        Currency("INR", 2, "₹", "Indian Rupee"),
        Currency("USD", 2, "$", "US Dollar"),
        Currency("EUR", 2, "€", "Euro"),
        Currency("GBP", 2, "£", "Pound Sterling"),
        Currency("AED", 2, "د.إ", "UAE Dirham"),
        Currency("KWD", 3, "د.ك", "Kuwaiti Dinar"),
        Currency("BHD", 3, ".د.ب", "Bahraini Dinar"),
        Currency("OMR", 3, "ر.ع.", "Omani Rial"),
        Currency("SAR", 2, "﷼", "Saudi Riyal"),
        Currency("QAR", 2, "ر.ق", "Qatari Riyal"),
        Currency("SGD", 2, "S$", "Singapore Dollar"),
        Currency("AUD", 2, "A$", "Australian Dollar"),
        Currency("CAD", 2, "C$", "Canadian Dollar"),
        Currency("CHF", 2, "CHF", "Swiss Franc"),
        Currency("JPY", 0, "¥", "Japanese Yen"),
        Currency("CNY", 2, "¥", "Chinese Yuan"),
    )
}


class MoneyError(ValueError):
    pass


def get_currency(code: str) -> Currency:
    try:
        return SUPPORTED_CURRENCIES[code.upper()]
    except KeyError as exc:
        raise MoneyError(f"Unsupported currency: {code}") from exc


@dataclass(frozen=True, order=True)
class Money:
    """Immutable amount in integer minor units. Arithmetic requires matching currencies."""

    minor: int
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.minor, int) or isinstance(self.minor, bool):
            raise MoneyError("Money.minor must be an int (minor units)")
        get_currency(self.currency)

    # -- construction ---------------------------------------------------------
    @classmethod
    def from_decimal(cls, amount: Decimal | str | int, currency: str) -> Money:
        """Convert a major-unit amount (e.g. ``"150.50"``) to minor units.

        Amounts with more precision than the currency allows are rejected rather
        than silently rounded, so user input is never altered without notice.
        """
        cur = get_currency(currency)
        try:
            value = Decimal(str(amount)) if not isinstance(amount, Decimal) else amount
        except InvalidOperation as exc:
            raise MoneyError(f"Invalid amount: {amount!r}") from exc
        if not value.is_finite():
            raise MoneyError("Amount must be finite")
        scaled = value.scaleb(cur.exponent)
        if scaled != scaled.to_integral_value():
            raise MoneyError(f"{cur.code} supports at most {cur.exponent} decimal places")
        return cls(int(scaled), cur.code)

    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(0, currency)

    # -- conversion -------------------------------------------------------------
    def to_decimal(self) -> Decimal:
        return Decimal(self.minor).scaleb(-get_currency(self.currency).exponent)

    def format(self, *, with_symbol: bool = True) -> str:
        cur = get_currency(self.currency)
        quantum = Decimal(1).scaleb(-cur.exponent)
        text = f"{abs(self.to_decimal().quantize(quantum)):,}"
        sign = "-" if self.minor < 0 else ""
        return f"{sign}{cur.symbol}{text}" if with_symbol else f"{sign}{text}"

    # -- arithmetic ---------------------------------------------------------------
    def _check(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError("Can only combine Money with Money")
        if other.currency != self.currency:
            raise MoneyError(f"Currency mismatch: {self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.minor + other.minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._check(other)
        return Money(self.minor - other.minor, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.minor, self.currency)

    def multiply(self, factor: Decimal | int | str) -> Money:
        """Multiply by a ratio using banker's rounding (e.g. for interest, FX)."""
        result = (Decimal(self.minor) * Decimal(str(factor))).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
        return Money(int(result), self.currency)

    def allocate(self, ratios: list[int]) -> list[Money]:
        """Split into parts proportional to ``ratios`` without losing a single minor
        unit (used for shared-expense splits). Remainders go to the first parts."""
        if not ratios or any(r < 0 for r in ratios) or sum(ratios) == 0:
            raise MoneyError("Ratios must be non-negative and not all zero")
        total = sum(ratios)
        sign = -1 if self.minor < 0 else 1
        amount = abs(self.minor)
        parts = [amount * r // total for r in ratios]
        remainder = amount - sum(parts)
        for i in range(remainder):
            parts[i % len(parts)] += 1
        return [Money(sign * p, self.currency) for p in parts]

    def convert(self, rate: Decimal | str, to_currency: str) -> Money:
        """Convert using ``rate`` (units of ``to_currency`` per 1 unit of self)."""
        target = get_currency(to_currency)
        major = self.to_decimal() * Decimal(str(rate))
        quantum = Decimal(1).scaleb(-target.exponent)
        return Money.from_decimal(major.quantize(quantum, rounding=ROUND_HALF_EVEN), target.code)
