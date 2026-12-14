from datetime import date

import pytest
from hukuk_calc.tenure import Tenure, add_months, tenure_between


def test_add_months_clamps_to_month_end() -> None:
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2018, 3, 15), 36) == date(2021, 3, 15)


def test_tenure_between_whole_years_months_days() -> None:
    assert tenure_between(date(2018, 3, 15), date(2026, 9, 30)) == Tenure(8, 6, 15)
    assert tenure_between(date(2018, 3, 15), date(2021, 3, 15)) == Tenure(3)
    assert tenure_between(date(2018, 3, 15), date(2021, 3, 16)) == Tenure(3, 0, 1)


def test_tenure_between_leap_day_start() -> None:
    assert tenure_between(date(2020, 2, 29), date(2021, 2, 28)) == Tenure(1)


def test_tenure_between_same_day_is_zero_and_reversed_is_an_error() -> None:
    assert tenure_between(date(2026, 1, 1), date(2026, 1, 1)) == Tenure(0)
    with pytest.raises(ValueError):
        tenure_between(date(2026, 1, 2), date(2026, 1, 1))


def test_tenure_text_and_validation() -> None:
    assert Tenure(3, 0, 1).text() == "3 yıl 1 gün"
    assert Tenure(0).text() == "0 gün"
    with pytest.raises(ValueError):
        Tenure(1, 12)
