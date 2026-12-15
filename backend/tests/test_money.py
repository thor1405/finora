from decimal import Decimal

import pytest

from app.core.money import Money, MoneyError


def test_from_decimal_uses_currency_exponent():
    assert Money.from_decimal("150.50", "INR").minor == 15050
    assert Money.from_decimal("1.234", "KWD").minor == 1234  # 3 minor digits
    assert Money.from_decimal("500", "JPY").minor == 500  # 0 minor digits


def test_rejects_excess_precision_instead_of_rounding():
    with pytest.raises(MoneyError):
        Money.from_decimal("10.005", "INR")
    with pytest.raises(MoneyError):
        Money.from_decimal("1.5", "JPY")


def test_rejects_float_minor_units_and_unknown_currency():
    with pytest.raises(MoneyError):
        Money(10.5, "INR")  # type: ignore[arg-type]
    with pytest.raises(MoneyError):
        Money(100, "XYZ")
    with pytest.raises(MoneyError):
        Money.from_decimal("NaN", "INR")


def test_arithmetic_is_exact_and_currency_safe():
    a = Money.from_decimal("0.10", "USD")
    b = Money.from_decimal("0.20", "USD")
    assert (a + b).to_decimal() == Decimal("0.30")  # the classic float bug does not happen
    assert (b - a - a - a).minor == -10
    with pytest.raises(MoneyError):
        a + Money(10, "INR")


def test_allocate_never_loses_minor_units():
    parts = Money(1000, "INR").allocate([1, 1, 1])
    assert [p.minor for p in parts] == [334, 333, 333]
    assert sum(p.minor for p in parts) == 1000
    neg = Money(-1001, "INR").allocate([50, 50])
    assert sum(p.minor for p in neg) == -1001


def test_multiply_uses_bankers_rounding():
    assert Money(5, "INR").multiply("0.5").minor == 2  # 2.5 -> 2
    assert Money(15, "INR").multiply("0.5").minor == 8  # 7.5 -> 8


def test_convert_between_currencies():
    kwd = Money.from_decimal("10.000", "KWD")
    inr = kwd.convert("271.4562", "INR")
    assert inr.to_decimal() == Decimal("2714.56")


def test_format():
    assert Money.from_decimal("123456.7", "INR").format() == "₹123,456.70"
    assert Money(-1500, "USD").format() == "-$15.00"
