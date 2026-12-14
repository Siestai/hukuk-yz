"""Length of service as years, months and days (calendar arithmetic, as the oracle workbook's
EDATE: the 31st of a shorter month is its last day)."""

import calendar
from dataclasses import dataclass
from datetime import date


def add_months(day: date, months: int) -> date:
    """`day` `months` calendar months later; the 31st of a shorter month is its last day."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True, order=True)
class Tenure:
    years: int
    months: int = 0
    days: int = 0

    def __post_init__(self) -> None:
        if min(self.years, self.months, self.days) < 0 or self.months > 11:
            raise ValueError("tenure: years, months (0-11) and days are not negative")

    @property
    def total_months(self) -> int:
        return 12 * self.years + self.months

    def text(self) -> str:
        parts = [(self.years, "yıl"), (self.months, "ay"), (self.days, "gün")]
        return " ".join(f"{n} {unit}" for n, unit in parts if n) or "0 gün"


def tenure_between(start: date, end: date) -> Tenure:
    """The service from `start` to `end` (the last day not counted): the whole months, then the
    days left."""
    if end < start:
        raise ValueError("the end of service is before its start")
    months = (end.year - start.year) * 12 + end.month - start.month
    while add_months(start, months) > end:
        months -= 1
    return Tenure(months // 12, months % 12, (end - add_months(start, months)).days)
