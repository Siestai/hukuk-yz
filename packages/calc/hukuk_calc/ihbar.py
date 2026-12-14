"""Notice period and notice pay (4857 m.17), by the termination date's law.

The period by the length of service: under 6 months 2 weeks; 6 months to 1.5 years 4; 1.5 to 3
years 6; over 3 years 8. The edges as in the oracle workbook ("Dosya ve Özet" E15, checked in its
"Yöntem Kontrolü" rows 19-20): exactly 6 months is 4 weeks, exactly 1.5 years 4, exactly 3 years
6; one day more than 3 years is 8. Notice pay = dressed daily wage x weeks x 7, the daily wage
being the monthly dressed gross / 30. Income tax on notice pay depends on the cumulative tax
base and is not computed."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from hukuk_calc.money import kurus
from hukuk_calc.params import damga_vergisi_orani
from hukuk_calc.tenure import Tenure
from hukuk_calc.wage import DAYS_PER_MONTH

NET_NOT_COMPUTED = (
    "Net tutar gelir vergisi için kümülatif vergi matrahına bağlıdır; hesaplanmamıştır."
)


def notice_weeks(tenure: Tenure) -> int:
    """The notice period in weeks for the length of service (4857 m.17/2)."""
    months, days = tenure.total_months, tenure.days
    if months < 6:
        return 2
    if (months, days) <= (18, 0):
        return 4
    if (months, days) <= (36, 0):
        return 6
    return 8


@dataclass(frozen=True)
class IhbarResult:
    weeks: int
    notice_days: int
    # The dressed daily wage, to the kuruş (shown); the amount is computed from the monthly wage.
    daily_wage: Decimal
    gross: Decimal
    # None: no verified rate for the date.
    damga_vergisi: Decimal | None
    notes: tuple[str, ...]


def ihbar_tazminati(monthly_dressed_gross: Decimal, tenure: Tenure, on: date) -> IhbarResult:
    """The gross notice pay of a termination on `on` after `tenure` of service, from the monthly
    dressed gross wage."""
    weeks = notice_weeks(tenure)
    notice_days = weeks * 7
    gross = kurus(monthly_dressed_gross * notice_days / DAYS_PER_MONTH)
    rate = damga_vergisi_orani(on)
    return IhbarResult(
        weeks=weeks,
        notice_days=notice_days,
        daily_wage=kurus(monthly_dressed_gross / DAYS_PER_MONTH),
        gross=gross,
        damga_vergisi=kurus(gross * rate.value) if rate else None,
        notes=(NET_NOT_COMPUTED,),
    )
