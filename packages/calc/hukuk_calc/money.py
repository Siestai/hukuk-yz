"""Money: `Decimal`, kuruş (two decimals), ROUND_HALF_UP, and the Turkish way of writing it."""

import re
from collections.abc import Iterator
from decimal import ROUND_HALF_UP, Decimal

KURUS = Decimal("0.01")


def kurus(value: Decimal) -> Decimal:
    """`value` rounded to the kuruş, half up."""
    return value.quantize(KURUS, rounding=ROUND_HALF_UP)


def format_tl(value: Decimal) -> str:
    """ "45.678,90 TL": thousands with a dot, decimals with a comma, always two decimals."""
    text = f"{kurus(value):,.2f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".") + " TL"


# An amount of TL written in text: "45.678,90 TL", "40.000 TL", "40000 TL", "₺40.000".
# The grouped form needs the dots at thousands; a lone number with no unit is no amount.
_NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?"
_AMOUNT = re.compile(
    rf"(?<![\w.,])(?:₺\s*({_NUMBER})|({_NUMBER})\s*(?:tl|₺|lira)(?!\w))", re.IGNORECASE
)


def parse_number(text: str) -> Decimal:
    """A Turkish-formatted number ("45.678,90", "40000") as a Decimal."""
    return Decimal(text.replace(".", "").replace(",", "."))


def amounts_in(text: str) -> Iterator[tuple[Decimal, int, int]]:
    """The TL amounts `text` writes, with where each starts and ends."""
    for m in _AMOUNT.finditer(text):
        yield parse_number(m.group(1) or m.group(2)), m.start(), m.end()
