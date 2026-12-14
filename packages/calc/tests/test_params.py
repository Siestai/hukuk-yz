from datetime import date, timedelta
from decimal import Decimal

import pytest
from hukuk_calc.params import _rows, damga_vergisi_orani, kidem_tavani, load_rows, lookup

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


def _row(start: date, end: date | None, amount: str = "1") -> dict[str, object]:
    return {
        "valid_from": start,
        "valid_to": end,
        "amount": amount,
        "source": "s",
        "verified": False,
        "source_status": "x",
    }


def test_loading_sorts_rows_by_valid_from() -> None:
    rows = load_rows(
        [_row(date(2025, 1, 1), date(2025, 12, 31)), _row(date(2024, 1, 1), date(2024, 12, 31))],
        "amount",
    )
    assert [p.valid_from.year for p in rows] == [2024, 2025]


@pytest.mark.parametrize(
    "rows",
    [
        [_row(date(2024, 1, 1), date(2024, 7, 1)), _row(date(2024, 7, 1), date(2024, 12, 31))],
        [_row(date(2024, 1, 1), None), _row(date(2025, 1, 1), date(2025, 12, 31))],
        [_row(date(2024, 1, 1), date(2024, 12, 31)), _row(date(2024, 6, 1), date(2024, 8, 31))],
        [_row(date(2024, 12, 31), date(2024, 1, 1))],
    ],
)
def test_loading_rejects_overlapping_or_inverted_periods(rows: list[dict[str, object]]) -> None:
    with pytest.raises(ValueError):
        load_rows(rows, "amount", "kidem_tavani")


def test_a_gap_between_periods_is_unknown_on_those_days() -> None:
    rows = load_rows(
        [_row(date(2024, 1, 1), date(2024, 6, 30)), _row(date(2024, 8, 1), date(2024, 12, 31))],
        "amount",
    )
    assert lookup(rows, date(2024, 6, 30)) is rows[0]
    assert lookup(rows, date(2024, 7, 15)) is None
    assert lookup(rows, date(2024, 8, 1)) is rows[1]


def test_the_shipped_table_loads_without_overlap_and_ceilings_are_contiguous() -> None:
    rows = _rows("kidem_tavani", "amount")
    assert len(rows) == 5
    for before, after in zip(rows, rows[1:], strict=False):
        assert before.valid_to is not None
        assert before.valid_to + timedelta(days=1) == after.valid_from


def test_every_ceiling_row_has_a_source_and_says_it_is_unverified() -> None:
    for row in _rows("kidem_tavani", "amount"):
        assert row.source.startswith("Excel: Parametreler!")
        assert row.verified is False
        assert row.source_status == "tek kaynak: oracle Excel; resmî genelge künyesi bekliyor"


def test_damga_vergisi_rate_source_and_start() -> None:
    found = damga_vergisi_orani(date(2026, 10, 10))
    assert found is not None and found.value == Decimal("0.00759")
    assert "Kıdem!C17" in found.source
    assert "488 sayılı Damga Vergisi Kanunu" in found.source and "IV-1-b" in found.source
    assert found.verified is True
    assert "valid_from" in found.note  # says why the start date is what it is
    assert damga_vergisi_orani(date(2024, 1, 1)) is found
    # Before the first period the engine supports the rate is unknown, not guessed.
    assert damga_vergisi_orani(date(2023, 12, 31)) is None
