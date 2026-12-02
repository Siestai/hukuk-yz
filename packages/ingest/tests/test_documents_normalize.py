"""Article-head layout normaliser of `hukuk-ingest documents` (task 27b)."""

import pytest

from hukuk_ingest.documents.normalize import normalize, normalize_line


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        # word glued to the number
        ("MADDE1 – (1) Bu Yönetmeliğin amacı", ["MADDE 1 – (1) Bu Yönetmeliğin amacı"]),
        ("GEÇİCİMADDE1 – 26/12/2003 tarihli", ["GEÇİCİ MADDE 1 – 26/12/2003 tarihli"]),
        # heading and head on one line
        ("Kapsam MADDE 2 –(1) Bu Yönetmelik", ["Kapsam", "MADDE 2 –(1) Bu Yönetmelik"]),
        ("Amaç Madde 1 — Bu Yönetmeliğin amacı", ["Amaç", "Madde 1 — Bu Yönetmeliğin amacı"]),
        # the last sentence of the previous article, the heading, the head
        (
            "yürütülür. Dayanak Madde 3 — Bu Yönetmelik",
            ["yürütülür.", "Dayanak", "Madde 3 — Bu Yönetmelik"],
        ),
        # two heads on one line
        ("a Madde 1 — b Madde 2 — c", ["a", "Madde 1 — b", "Madde 2 — c"]),
        # "GEÇİCİ" / "EK" before the word belong to the head
        ("Geçici Madde 2 - metin", ["Geçici Madde 2 - metin"]),
        ("son. Başlık EK MADDE 3 – metin", ["son.", "Başlık", "EK MADDE 3 – metin"]),
        # OCR letters for digits in a head number
        ("Madde l —BuYönetmeliğin amacı", ["Madde 1 —BuYönetmeliğin amacı"]),
        ("Madde I — Bu Yönetmeliğin amacı", ["Madde 1 — Bu Yönetmeliğin amacı"]),
        ("MADDE 1O – (1) metin", ["MADDE 10 – (1) metin"]),
        ("Amaç Madde l — metin", ["Amaç", "Madde 1 — metin"]),
        # ... but not without a head dash, nor a number that would start with 0
        ("Madde I ve II birlikte", ["Madde I ve II birlikte"]),
        ("MADDE O – metin", ["MADDE O – metin"]),
        # not a head: a reference in running text, no dash after the number
        ("Kanunun 53 üncü maddesi uyarınca", ["Kanunun 53 üncü maddesi uyarınca"]),
        ("bu Yönetmeliğin Madde 4 hükmü", ["bu Yönetmeliğin Madde 4 hükmü"]),
    ],
)
def test_normalize_line(line: str, expected: list[str]) -> None:
    assert normalize_line(line) == expected


def test_a_long_tail_before_a_head_is_not_taken_as_its_heading() -> None:
    tail = "uzun bir cümle " * 10
    line = f"önceki. {tail.strip()} Madde 5 — metin"
    assert normalize_line(line) == [f"önceki. {tail.strip()}", "Madde 5 — metin"]


def test_normalize_counts_the_lines_it_rewrote() -> None:
    text = "BAŞLIK\nAmaç\nMADDE 1 – metin.\nKapsam MADDE 2 – metin.\nMADDE3 – metin."
    out, changed = normalize(text)
    assert changed == 2
    assert out.split("\n") == [
        "BAŞLIK",
        "Amaç",
        "MADDE 1 – metin.",
        "Kapsam",
        "MADDE 2 – metin.",
        "MADDE 3 – metin.",
    ]
