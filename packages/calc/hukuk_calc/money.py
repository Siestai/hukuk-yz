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


# An amount of TL written in text: "45.678,90 TL", "40.000 TL", "40000 TL", "56 000 TL",
# "₺40.000", "56.000 Türk Lirası", "56 bin TL", "1,5 milyon TL". The grouped forms need their
# thousands groups whole ("56 000", not "000"); a lone number with no unit is no amount.
_NUMBER = (
    r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?"
    r"|\d{1,3}(?:[ \u00a0]\d{3})+(?:,\d{1,2})?"
    r"|\d+(?:,\d{1,2})?"
)
_SCALE = r"bin|milyon"
_UNIT = r"(?:tl|₺|(?:türk\s+)?lira(?:sı)?)(?!\w)"
_AMOUNT = re.compile(
    rf"(?<![\w.,])(?:₺\s*(?P<n1>{_NUMBER})(?:\s*(?P<s1>{_SCALE})(?!\w))?"
    rf"|(?P<n2>{_NUMBER})\s*(?:(?P<s2>{_SCALE})\s*)?{_UNIT}"
    rf"|(?P<s3>{_SCALE})\s*{_UNIT})",
    re.IGNORECASE,
)
_SCALES = {"bin": Decimal(1000), "milyon": Decimal(1_000_000)}


def parse_number(text: str) -> Decimal:
    """A Turkish-formatted number ("45.678,90", "40000") as a Decimal."""
    return Decimal(re.sub(r"[.\s\u00a0]", "", text).replace(",", "."))


def amounts_in(text: str) -> Iterator[tuple[Decimal, int, int]]:
    """The TL amounts `text` writes, with where each starts and ends."""
    for m in _AMOUNT.finditer(text):
        number = m["n1"] or m["n2"]
        scale = m["s1"] or m["s2"] or m["s3"]
        value = parse_number(number) if number else Decimal(1)
        yield value * _SCALES[scale.lower()] if scale else value, m.start(), m.end()
