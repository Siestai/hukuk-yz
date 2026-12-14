from decimal import Decimal

import pytest
from hukuk_calc.money import amounts_in, format_tl, kurus, parse_number


def test_kurus_rounds_half_up() -> None:
    assert kurus(Decimal("1.005")) == Decimal("1.01")
    assert kurus(Decimal("1.004")) == Decimal("1.00")
    assert kurus(Decimal("-1.005")) == Decimal("-1.01")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("45678.9"), "45.678,90 TL"),
        (Decimal("0"), "0,00 TL"),
        (Decimal("1234567.891"), "1.234.567,89 TL"),
        (Decimal("999.995"), "1.000,00 TL"),
    ],
)
def test_format_tl(value: Decimal, text: str) -> None:
    assert format_tl(value) == text


def test_parse_number_turkish_format() -> None:
    assert parse_number("45.678,90") == Decimal("45678.90")
    assert parse_number("40000") == Decimal("40000")


def test_amounts_in_finds_tl_amounts_only() -> None:
    text = "Brüt ücret 40.000 TL, ihbar 18.666,67 TL; 6 hafta ve 2026 yılı, ₺1.200 ile 300 lira."
    assert [a for a, _, _ in amounts_in(text)] == [
        Decimal("40000"),
        Decimal("18666.67"),
        Decimal("1200"),
        Decimal("300"),
    ]


def test_amounts_in_ignores_numbers_inside_dates_and_words() -> None:
    assert list(amounts_in("10.10.2026 tarihinde 6 hafta, 40.000 TLX")) == []
