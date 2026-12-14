from decimal import Decimal

from hukuk_calc.wage import dressed_wage


def test_dressed_wage_adds_regular_monthly_benefits() -> None:
    assert dressed_wage(Decimal("40000"), [Decimal("3900"), Decimal("2600")]) == Decimal("46500.00")


def test_dressed_wage_without_benefits_is_the_wage() -> None:
    assert dressed_wage(Decimal("40000")) == Decimal("40000.00")
