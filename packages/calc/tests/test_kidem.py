from datetime import date
from decimal import Decimal

import pytest
from hukuk_calc.kidem import (
    CEILING_UNKNOWN,
    UNDER_ONE_YEAR,
    kidem_tazminati,
    severance_gross,
)
from hukuk_calc.tenure import Tenure

# Oracle pairs: "Bilirkişi İşçilik Alacakları Hesaplama Robotu v3.5 (2026).xlsx", Kıdem!C10:C17:
# esas = MIN(giydirilmiş, tavan); brüt = esas x yıl + esas/12 x ay + esas/365 x gün, ROUND 2;
# damga = ROUND(brüt x 0,00759, 2).


@pytest.mark.parametrize(
    ("base", "tenure", "gross"),
    [
        # Sümer/Kayırgan s.808, Hesaplama 1 ("Yöntem Kontrolü" C6/D6). The book writes 72.782,38
        # (it rounds the kuruş down); the workbook's tolerance is 0,01. Ours: 72.782,39.
        ("17196.40", Tenure(4, 2, 24), "72782.39"),
        # Örnek dosya ("Yöntem Kontrolü" C26/D26), below the ceiling.
        ("60869.86", Tenure(8, 6, 15), "519895.31"),
        # Karayel Rapor 5 s.337 ("Yöntem Kontrolü" C69/D69): the ceiling 3.541,37 as the base;
        # in USD at 2,6024 the book has 12.461,35.
        ("3541.37", Tenure(9, 1, 27), "32429.41"),
        # Karayel p0172/s.173 ("Kitap Karşılaştırması"!C43, robot result; the book has 2.469,28):
        # 27.09.2014-25.01.2016 = 1 year 3 months 29 days, base 1.861,24 (F43). The book counts the
        # last stretch as 28 days and rounds the meal pay, so it differs by 5,15 TL; ours follows
        # the calendar and the robot.
        ("1861.24", Tenure(1, 3, 29), "2474.43"),
    ],
)
def test_severance_gross_oracle_pairs(base: str, tenure: Tenure, gross: str) -> None:
    assert severance_gross(Decimal(base), tenure) == Decimal(gross)


# By-hand pairs (not taken from a workbook cell): whole years only; months; the leap-year-free
# day part (/365).
@pytest.mark.parametrize(
    ("base", "tenure", "gross"),
    [
        ("40000", Tenure(5), "200000.00"),
        ("30000", Tenure(1, 0, 29), "32383.56"),
        ("12000", Tenure(2, 6), "30000.00"),
    ],
)
def test_severance_gross_by_hand_pairs(base: str, tenure: Tenure, gross: str) -> None:
    assert severance_gross(Decimal(base), tenure) == Decimal(gross)


def test_severance_in_usd_matches_the_book() -> None:
    assert (severance_gross(Decimal("3541.37"), Tenure(9, 1, 27)) / Decimal("2.6024")).quantize(
        Decimal("0.01")
    ) == Decimal("12461.35")


def test_kidem_ceiling_is_flagged_unverified_while_it_has_one_source() -> None:
    assert kidem_tazminati(Decimal("40000"), Tenure(5), date(2026, 3, 1)).ceiling_verified is False


def test_kidem_below_the_ceiling() -> None:
    r = kidem_tazminati(Decimal("40000"), Tenure(5), date(2026, 3, 1))
    assert r.ceiling == Decimal("64948.77")
    assert r.capped is False
    assert r.base_wage == Decimal("40000")
    assert r.gross == Decimal("200000.00")
    assert r.uncapped_gross == r.gross
    assert r.damga_vergisi == Decimal("1518.00")  # 200.000 x 0,00759
    assert r.net == Decimal("198482.00")


def test_kidem_above_the_ceiling_uses_the_ceiling_of_the_termination_date() -> None:
    # 2025-03-01 falls in 2025/1: ceiling 46.655,43; 3 years x 46.655,43.
    r = kidem_tazminati(Decimal("100000"), Tenure(3), date(2025, 3, 1))
    assert r.capped is True
    assert r.base_wage == Decimal("46655.43")
    assert r.gross == Decimal("139966.29")
    assert r.uncapped_gross == Decimal("300000.00")
    # The same wage a half year later meets the next period's ceiling.
    later = kidem_tazminati(Decimal("100000"), Tenure(3), date(2025, 7, 1))
    assert later.base_wage == Decimal("53919.68")


def test_kidem_ceiling_period_edges() -> None:
    last = kidem_tazminati(Decimal("100000"), Tenure(1), date(2024, 6, 30))
    first = kidem_tazminati(Decimal("100000"), Tenure(1), date(2024, 7, 1))
    assert (last.base_wage, first.base_wage) == (Decimal("35058.58"), Decimal("41828.42"))


def test_kidem_with_partial_year_above_the_ceiling() -> None:
    r = kidem_tazminati(Decimal("50000"), Tenure(2, 3, 10), date(2024, 3, 1))
    assert r.gross == Decimal("79842.31")  # 35.058,58 x 2 + /12 x 3 + /365 x 10


def test_kidem_unknown_ceiling_gives_the_uncapped_upper_bound_only() -> None:
    r = kidem_tazminati(Decimal("40000"), Tenure(3), date(2026, 10, 10))
    assert r.ceiling is None
    assert r.gross is None and r.net is None and r.damga_vergisi is None
    assert r.uncapped_gross == Decimal("120000.00")
    assert r.notes == (CEILING_UNKNOWN,)


def test_kidem_under_one_year_computes_nothing() -> None:
    r = kidem_tazminati(Decimal("40000"), Tenure(0, 11, 29), date(2026, 3, 1))
    assert r.reaches_one_year is False
    assert r.gross is None and r.uncapped_gross is None
    assert r.notes == (UNDER_ONE_YEAR,)


def test_kidem_exactly_one_year_is_computed() -> None:
    r = kidem_tazminati(Decimal("30000"), Tenure(1), date(2026, 3, 1))
    assert r.gross == Decimal("30000.00")
