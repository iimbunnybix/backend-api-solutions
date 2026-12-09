"""Convert decimal amounts to a payment provider's integer "minor units".

Payment APIs take amounts as integers in the currency's smallest unit. The
original code multiplied every amount by 100, which is right for USD but not
for JPY (no minor unit, so ¥500 became 50,000 = ¥50,000) or for KWD/BHD
(three decimals, so 1.250 KWD became 125 = 0.125 KWD). The fix looks up each
currency's ISO 4217 exponent, uses Decimal so no float rounding creeps in,
and rejects unknown currencies and amounts more precise than the currency.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

# Original assumption: every currency has two decimal places.
ASSUMED_DECIMALS = 2

# ISO 4217 minor-unit exponents for the currencies we accept.
# Unknown currencies are rejected instead of guessed.
CURRENCY_EXPONENTS: dict[str, int] = {
    "USD": 2, "EUR": 2, "GBP": 2, "INR": 2, "AUD": 2,
    "JPY": 0, "KRW": 0, "VND": 0, "CLP": 0, "ISK": 0,
    "KWD": 3, "BHD": 3, "OMR": 3, "JOD": 3, "TND": 3,
}


class AmountError(ValueError):
    """The amount or currency cannot be sent to the provider safely."""


def naive_to_minor_units(amount: str, currency: str) -> int:
    """Original code: multiply by 100 regardless of currency (and via float)."""
    return int(round(float(amount) * 10 ** ASSUMED_DECIMALS))


def currency_exponent(currency: str) -> int:
    """Return the number of decimal places the currency uses, or raise."""
    code = currency.strip().upper()
    if code not in CURRENCY_EXPONENTS:
        raise AmountError(f"unsupported currency {currency!r}")
    return CURRENCY_EXPONENTS[code]


def parse_amount(amount: str) -> Decimal:
    """Parse a decimal string into a finite, positive Decimal."""
    try:
        value = Decimal(amount)
    except InvalidOperation:
        raise AmountError(f"not a number: {amount!r}") from None
    # Decimal accepts "NaN" and "Infinity"; neither is a price.
    if not value.is_finite():
        raise AmountError(f"not a finite amount: {amount!r}")
    if value <= 0:
        raise AmountError(f"amount must be positive: {amount!r}")
    return value


def to_minor_units(amount: str, currency: str) -> int:
    """Fixed conversion: scale by the currency's own exponent, exactly."""
    exponent = currency_exponent(currency)
    value = parse_amount(amount)
    scaled = value.scaleb(exponent)
    # A fractional result means the amount has more decimals than the
    # currency allows (e.g. ¥10.5). Rounding silently would change the price.
    if scaled != scaled.to_integral_value():
        raise AmountError(
            f"{amount} has more than {exponent} decimal places for {currency}")
    return int(scaled)


def from_minor_units(minor: int, currency: str) -> Decimal:
    """Turn a provider amount back into a decimal, for receipts and refunds."""
    exponent = currency_exponent(currency)
    return Decimal(minor).scaleb(-exponent)
