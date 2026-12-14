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


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("ücretim 56.000 Türk Lirası", "56000"),
        ("ücretim 56.000,50 Türk lirası idi", "56000.50"),
        ("ücretim 56 bin TL", "56000"),
        ("ücretim bin TL", "1000"),
        ("tazminat 1,5 milyon TL", "1500000"),
        ("tazminat 2 milyon lira", "2000000"),
        ("ücretim 56 000 TL", "56000"),
        ("ücretim 1 056 000,25 TL", "1056000.25"),
        ("ücretim ₺56 bin", "56000"),
    ],
)
def test_amounts_in_reads_unit_scale_and_spaced_thousands(text: str, amount: str) -> None:
    assert [a for a, _, _ in amounts_in(text)] == [Decimal(amount)]


@pytest.mark.parametrize(
    "text",
    [
        "56 bin kişi çalışıyor",  # a scale with no unit
        "1,5 milyon kişi",
        "ücretim 56 000",  # spaced thousands, no unit
        "bin tane",
        "56 binlik",
    ],
)
def test_amounts_in_ignores_scale_and_spaced_thousands_without_a_unit(text: str) -> None:
    assert list(amounts_in(text)) == []


def test_spaced_thousands_are_not_read_as_zero_or_000() -> None:
    values = [a for a, _, _ in amounts_in("brüt 56 000 TL, yemek 2 000 TL")]
    assert values == [Decimal("56000"), Decimal("2000")]
