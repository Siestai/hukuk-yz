from datetime import date
from decimal import Decimal

import pytest
from hukuk_calc.ihbar import NET_NOT_COMPUTED, ihbar_tazminati, notice_weeks
from hukuk_calc.tenure import Tenure, tenure_between

# Oracle pairs: "Bilirkişi İşçilik Alacakları Hesaplama Robotu v3.5 (2026).xlsx".
# Weeks: 'Dosya ve Özet'!E15 (EDATE edges); amount: İhbar!C7:C11 (daily = monthly / 30, x days).


@pytest.mark.parametrize(
    ("start", "end", "weeks"),
    [
        (date(2026, 1, 1), date(2026, 6, 30), 2),  # E15: end < EDATE(start, 6)
        (date(2026, 1, 1), date(2026, 7, 1), 4),  # exactly 6 months
        (date(2018, 3, 15), date(2019, 9, 14), 4),
        (date(2018, 3, 15), date(2019, 9, 15), 4),  # "Yöntem Kontrolü" C19/D19: exactly 18 months
        (date(2018, 3, 15), date(2019, 9, 16), 6),
        (date(2018, 3, 15), date(2021, 3, 15), 6),  # C20/D20: exactly 3 years
        (date(2018, 3, 15), date(2021, 3, 16), 8),  # 3 years and 1 day
        (date(2018, 3, 15), date(2026, 9, 30), 8),
    ],
)
def test_notice_weeks_edges(start: date, end: date, weeks: int) -> None:
    assert notice_weeks(tenure_between(start, end)) == weeks


def test_notice_weeks_from_a_stated_length() -> None:
    assert notice_weeks(Tenure(0, 5, 29)) == 2
    assert notice_weeks(Tenure(3)) == 6
    assert notice_weeks(Tenure(3, 0, 1)) == 8


@pytest.mark.parametrize(
    ("monthly", "tenure", "on", "weeks", "gross"),
    [
        # Sümer/Kayırgan s.836, Hesaplama 1 ("Yöntem Kontrolü" C7/D7): 67,65 x 56 = 3.788,40
        ("2029.50", Tenure(4, 1, 16), date(2018, 6, 1), 8, "3788.40"),
        # Örnek dosya ("Yöntem Kontrolü" C27/D27): 8 hafta, giydirilmiş 60.869,86 (D24)
        ("60869.86", Tenure(8, 6, 15), date(2026, 9, 30), 8, "113623.74"),
        # Karayel p0174/s.175 ("Kitap Karşılaştırması"!B46/C46): 6 weeks x 142,50 daily = 5.985,00.
        # The cell gives the daily wage and the weeks only; the tenure (2 years) and the date are
        # ours, chosen to fall in the 1,5-3 years band (6 weeks); monthly = 142,50 x 30.
        ("4275", Tenure(2), date(2020, 1, 1), 6, "5985.00"),
    ],
)
def test_ihbar_oracle_pairs(monthly: str, tenure: Tenure, on: date, weeks: int, gross: str) -> None:
    result = ihbar_tazminati(Decimal(monthly), tenure, on)
    assert result.weeks == weeks
    assert result.notice_days == weeks * 7
    assert result.gross == Decimal(gross)


# By-hand pairs (not taken from a workbook cell): edges at 1 TL a day, and the 2026 minimum wage
# (Parametreler!C32 = 33.030, only the wage is the workbook's) for under 6 months: 14 days.
@pytest.mark.parametrize(
    ("monthly", "tenure", "on", "weeks", "gross"),
    [
        ("30000", Tenure(1, 6), date(2019, 9, 15), 4, "28000.00"),
        ("30000", Tenure(3), date(2021, 3, 15), 6, "42000.00"),
        ("30000", Tenure(3, 0, 1), date(2021, 3, 16), 8, "56000.00"),
        ("33030", Tenure(0, 5, 29), date(2026, 6, 30), 2, "15414.00"),
    ],
)
def test_ihbar_by_hand_pairs(
    monthly: str, tenure: Tenure, on: date, weeks: int, gross: str
) -> None:
    result = ihbar_tazminati(Decimal(monthly), tenure, on)
    assert result.weeks == weeks
    assert result.gross == Decimal(gross)


def test_ihbar_daily_wage_damga_and_net_note() -> None:
    result = ihbar_tazminati(Decimal("40000"), Tenure(3), date(2026, 10, 10))
    assert result.weeks == 6
    assert result.daily_wage == Decimal("1333.33")
    assert result.gross == Decimal("56000.00")  # 40.000 / 30 x 42
    assert result.damga_vergisi == Decimal("425.04")  # 56.000 x 0,00759
    assert result.notes == (NET_NOT_COMPUTED,)


def test_ihbar_damga_unknown_outside_the_table() -> None:
    result = ihbar_tazminati(Decimal("40000"), Tenure(3), date(2020, 1, 1))
    assert result.damga_vergisi is None
    assert result.gross == Decimal("56000.00")
