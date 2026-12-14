from datetime import date
from decimal import Decimal

import pytest
from hukuk_calc.params import damga_vergisi_orani, kidem_tavani

# Oracle: "Bilirkişi İşçilik Alacakları Hesaplama Robotu v3.5 (2026).xlsx", Parametreler!A36:C71.
# Only the periods two sources confirm are rows (md. 25); the value is the workbook's.
CEILINGS = [
    (date(2024, 1, 1), "35058.58"),  # C66
    (date(2024, 6, 30), "35058.58"),
    (date(2024, 7, 1), "41828.42"),  # C67
    (date(2025, 1, 1), "46655.43"),  # C68
    (date(2025, 7, 1), "53919.68"),  # C69
    (date(2025, 12, 31), "53919.68"),
    (date(2026, 1, 1), "64948.77"),  # C70; "Yöntem Kontrolü" C16 (01.03.2026)
    (date(2026, 3, 1), "64948.77"),
    (date(2026, 6, 30), "64948.77"),
]


@pytest.mark.parametrize(("day", "amount"), CEILINGS)
def test_kidem_tavani_by_termination_date(day: date, amount: str) -> None:
    found = kidem_tavani(day)
    assert found is not None
    assert found.value == Decimal(amount)
    assert found.source


@pytest.mark.parametrize(
    "day",
    [
        date(2023, 12, 31),  # before the table: not entered
        date(2026, 7, 1),  # the workbook's row C71 is one source: not entered
        date(2026, 9, 30),
        date(2026, 12, 14),
    ],
)
def test_kidem_tavani_unknown_periods_are_none(day: date) -> None:
    assert kidem_tavani(day) is None


def test_periods_do_not_overlap_and_every_row_has_a_source() -> None:
    days = [date(y, m, 1) for y in range(2024, 2027) for m in (1, 7)]
    for day in days:
        found = kidem_tavani(day)
        assert found is None or found.holds_on(day)
        assert found is None or found.source.startswith("Excel: Parametreler!")


def test_damga_vergisi_rate() -> None:
    found = damga_vergisi_orani(date(2026, 10, 10))
    assert found is not None and found.value == Decimal("0.00759")  # Kıdem!C17
    assert damga_vergisi_orani(date(2023, 12, 31)) is None
