"""Severance pay (1475 m.14): 30 days of the dressed gross wage for every full year, the part of
a year in proportion (months /12, days /365, as the oracle workbook's Kıdem!C11:C13), the wage
limited by the ceiling of the termination date. No severance under one year of service. Whether
the right arises (the reason for termination) is no business of this package."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from hukuk_calc.money import kurus
from hukuk_calc.params import damga_vergisi_orani, kidem_tavani
from hukuk_calc.tenure import Tenure

DAYS_PER_YEAR = Decimal(365)
UNDER_ONE_YEAR = "Bir yıldan az hizmette kıdem tazminatı hesaplanmaz."
CEILING_UNKNOWN = (
    "Fesih tarihindeki kıdem tazminatı tavanı doğrulanmış kaynaklarda bulunamadığından tavanlı "
    "tutar hesaplanmamıştır; tavansız brüt tutar üst sınırdır, tavan aşılıyorsa gerçek tutar "
    "ondan düşüktür."
)
INCOME_TAX_EXEMPT = "Kıdem tazminatı gelir vergisinden istisnadır (GVK m.25/7)."


def severance_gross(base_wage: Decimal, tenure: Tenure) -> Decimal:
    """base x years + base/12 x months + base/365 x days, summed before rounding."""
    return kurus(
        base_wage * tenure.years
        + base_wage / 12 * tenure.months
        + base_wage / DAYS_PER_YEAR * tenure.days
    )


@dataclass(frozen=True)
class KidemResult:
    # False: under one year, nothing is computed.
    reaches_one_year: bool
    # The ceiling of the termination date; None: not verified (see `uncapped_gross`).
    ceiling: Decimal | None
    ceiling_source: str | None
    # False: the ceiling stands on one source (see `Param.verified`); the answer must say so.
    ceiling_verified: bool
    # The wage the amount rests on: the dressed wage, limited by the ceiling when it is known.
    base_wage: Decimal | None
    capped: bool
    # The amount with the ceiling applied; None when the ceiling is unknown or under one year.
    gross: Decimal | None
    # The amount with no ceiling: when the ceiling is unknown, an upper bound.
    uncapped_gross: Decimal | None
    damga_vergisi: Decimal | None
    net: Decimal | None
    notes: tuple[str, ...]


def kidem_tazminati(monthly_dressed_gross: Decimal, tenure: Tenure, on: date) -> KidemResult:
    """The severance pay of a termination on `on` after `tenure`, from the monthly dressed gross
    wage."""
    if tenure.years < 1:
        return KidemResult(
            False, None, None, False, None, False, None, None, None, None, (UNDER_ONE_YEAR,)
        )
    uncapped = severance_gross(monthly_dressed_gross, tenure)
    ceiling = kidem_tavani(on)
    if ceiling is None:
        return KidemResult(
            True, None, None, False, None, False, None, uncapped, None, None, (CEILING_UNKNOWN,)
        )
    base = min(monthly_dressed_gross, ceiling.value)
    gross = severance_gross(base, tenure)
    rate = damga_vergisi_orani(on)
    damga = kurus(gross * rate.value) if rate else None
    return KidemResult(
        True,
        ceiling.value,
        ceiling.source,
        ceiling.verified,
        base,
        monthly_dressed_gross > ceiling.value,
        gross,
        uncapped,
        damga,
        gross - damga if damga is not None else None,
        (INCOME_TAX_EXEMPT,),
    )
