"""The wage the severance and notice pay rest on: the dressed (giydirilmiş) gross wage."""

from collections.abc import Iterable
from decimal import Decimal

from hukuk_calc.money import kurus

# Days of a month in the daily wage (4857 m.17; the oracle workbook's Giydirilmiş Ücret!B17).
DAYS_PER_MONTH = Decimal(30)


def dressed_wage(base: Decimal, regular_benefits: Iterable[Decimal] = ()) -> Decimal:
    """The monthly gross wage plus the regular monthly benefits that can be measured in money
    (1475 m.14; 4857 m.17 last paragraph)."""
    return kurus(base + sum(regular_benefits, Decimal(0)))
