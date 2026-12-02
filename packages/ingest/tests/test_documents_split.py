"""Path choice, windows and parts of `hukuk-ingest documents` (task 27b).

The fixtures are short excerpts of the real Mevzuat files (official texts; contact lines,
verification codes and signer names removed)."""

from pathlib import Path

import pytest

from hukuk_ingest.documents.run import choose
from hukuk_ingest.documents.split import (
    ARTICLES,
    HEADINGS,
    MAX_UNIT_CHARS,
    WINDOW_MAX_CHARS,
    WINDOW_MIN_CHARS,
    WINDOWS,
    article_unit,
    looks_broken,
    split_parts,
    tab_toc,
    try_articles,
    try_headings,
    windows,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"


@pytest.mark.parametrize(
    ("fixture", "kind", "path", "units"),
    [
        # "MADDE1 –": the word glued to the number (İSG, Biyolojik Etkenler Yönetmeliği)
        ("yonetmelik_glued_heads.txt", "yonetmelik", ARTICLES, ["m.1", "m.2", "m.3", "m.4"]),
        # "Amaç Madde 1 —": heading and head on one line (Yıllık Ücretli İzin Yönetmeliği)
        ("yonetmelik_inline_heads.txt", "yonetmelik", ARTICLES, ["m.1", "m.2", "m.3"]),
        # "Kapsam MADDE 2 –(1)" (Elle Taşıma İşleri Yönetmeliği)
        (
            "yonetmelik_heading_before_head.txt",
            "yonetmelik",
            ARTICLES,
            [f"m.{n}" for n in range(1, 13)],
        ),
        # numbered headings (SGK Genelgesi 2026/21, first two pages)
        ("genelge_headings.txt", "genelge", HEADINGS, ["1", "2"]),
        # a letter without structure (SGK genel yazısı, 15.01.2026)
        ("genel_yazi_letter.txt", "genel_yazi", WINDOWS, ["b.1"]),
    ],
)
def test_path_choice_on_real_excerpts(fixture: str, kind: str, path: str, units: list[str]) -> None:
    choice = choose((FIXTURES / fixture).read_text(encoding="utf-8"), kind)
    assert choice.path == path
    assert [u.unit for u in choice.units] == units


def test_the_normalised_heading_is_the_article_heading() -> None:
    choice = choose((FIXTURES / "yonetmelik_heading_before_head.txt").read_text(), "yonetmelik")
    assert [u.heading for u in choice.units[:3]] == ["Amaç", "Kapsam", "Dayanak"]
    assert choice.warnings == ["layout_normalized:3"]


def test_the_paths_tried_before_are_recorded() -> None:
    choice = choose((FIXTURES / "genel_yazi_letter.txt").read_text(), "genel_yazi")
    assert [(t.path, t.reason) for t in choice.tried] == [
        ("headings", "too_few:0"),
        ("articles", "too_few:0"),
    ]


BODY = "Bu madde, işverenin yükümlülüklerini ve çalışanın haklarını ayrıntılı olarak düzenler."


def _articles(numbers: list[int], body: str = BODY) -> str:
    return "BAŞLIK YÖNETMELİĞİ\n" + "\n".join(f"Başlık\nMADDE {n} – {body}" for n in numbers)


def test_articles_need_at_least_three() -> None:
    assert try_articles(_articles([1, 2]))[2] == "too_few:2"
    assert try_articles(_articles([1, 2, 3]))[2] is None


def test_articles_with_many_numbering_gaps_are_not_taken() -> None:
    # 4 gaps in 8 articles: above MAX_NUMBERING_SHARE
    snap, _, reason = try_articles(_articles([1, 3, 5, 7, 9, 10, 11, 12]))
    assert snap is None and reason == "numbering:4/8"
    # one gap in 10 articles is a few
    assert try_articles(_articles([1, 2, 3, 4, 5, 6, 7, 8, 9, 11]))[2] is None


def test_articles_quoted_in_a_letter_do_not_cover_it() -> None:
    letter = "Konu: Uygulama\n" + "Açıklama metni uzundur ve devam eder.\n" * 60
    quoted = letter + "\n".join(f"MADDE {n} – Alıntı." for n in (1, 2, 3))
    assert try_articles(quoted)[2].startswith("coverage:")  # type: ignore[union-attr]


def test_headings_need_two_and_cover_half_the_text() -> None:
    assert try_headings("Giriş metni.\n1- Tek başlık\nmetin.")[1] == "too_few:1"
    filler = "Uzun açıklama satırı burada devam eder.\n" * 40
    sparse = filler + "1- Başlık\nkısa.\n2- Başlık\nkısa."
    assert try_headings(sparse)[1].startswith("coverage:")  # type: ignore[union-attr]
    dense = "1- Birinci\n" + filler + "2- İkinci\n" + filler
    split, reason = try_headings(dense)
    assert reason is None and [s.section_no for s in split.sections] == ["1", "2"]  # type: ignore[union-attr]


def test_a_tab_separated_table_of_contents_is_read_as_one() -> None:
    toc = "İÇİNDEKİLER\n" + "\n".join(f"{n}. Başlık {n}\t{n}" for n in range(1, 6))
    assert tab_toc(toc).splitlines()[1] == "1. Başlık 1 ..... 1"
    short = "1. Başlık\t1\n2. Başlık\t2"
    assert tab_toc(short) == short  # fewer than TAB_TOC_MIN_LINES: a table, not a contents


def test_windows_cut_at_paragraph_ends_within_the_bounds() -> None:
    paragraph = ("Bu bir cümledir ve uzun bir paragrafın parçasıdır. " * 12).strip() + "\n"
    text = paragraph * 40
    units = windows(text)
    assert [u.unit for u in units] == [f"b.{k}" for k in range(1, len(units) + 1)]
    assert all(WINDOW_MIN_CHARS <= len(u.text) <= WINDOW_MAX_CHARS for u in units[:-1])
    assert all(u.text.endswith(".") for u in units)
    assert all(u.warnings == ["window"] for u in units)
    assert "".join(u.text for u in units).replace("\n", "") == text.replace("\n", "")


def test_a_window_without_a_paragraph_end_is_cut_at_a_line_and_says_so() -> None:
    text = "\n".join("satır devam ediyor" for _ in range(600))
    units = windows(text)
    assert len(units) > 1
    assert "cut_inside_paragraph" in units[0].warnings


def test_a_closing_parenthesis_ends_a_paragraph_only_after_a_sentence_end() -> None:
    """ "(1)" or "a)" at a line end is a label or a reference: the window is not cut there."""
    label = "Bu fıkrada sayılan hususlar şunlardır ve bentlerde gösterilir (bkz. (1)\n"
    closed = "Bu hüküm her işyerinde aynen uygulanır (Ek: RG-1/1/2020-31000.)\n"
    units = windows(label * 60 + closed * 60)
    assert units[0].text.endswith(".)")
    assert "cut_inside_paragraph" not in units[0].warnings
    assert all(not u.text.endswith("(1)") for u in units[:-1])


def test_a_long_unit_is_cut_into_parts_at_paragraph_ends() -> None:
    paragraph = ("Cümle burada biter. " * 20).strip() + "\n"
    text = paragraph * 100  # ~40k
    parts = split_parts(text)
    assert len(parts) == 4
    assert all(len(p) <= MAX_UNIT_CHARS for p, _ in parts)
    assert all(p.endswith(".") and not forced for p, forced in parts)
    assert split_parts("kısa metin") == [("kısa metin", False)]


def test_long_units_get_part_numbers() -> None:
    long_article = ("Cümle burada biter. " * 20 + "\n") * 60
    text = "BAŞLIK YÖNETMELİĞİ\n" + "\n".join(
        f"Başlık\nMADDE {n} – {long_article if n == 2 else 'Kısa.'}" for n in (1, 2, 3)
    )
    from hukuk_ingest.documents.run import _parts

    units = _parts(choose(text, "yonetmelik").units)
    names = [u.unit for u in units]
    assert names[0] == "m.1" and names[-1] == "m.3"
    assert names[1:-1] == [f"m.2/{k}" for k in range(1, len(names) - 1)]
    assert units[1].warnings[-1] == f"part:1/{len(names) - 2}"
    assert [u.ordinal for u in units] == list(range(len(units)))


def test_article_units() -> None:
    assert article_unit("4") == "m.4"
    assert article_unit("4/A") == "m.4/A"
    assert article_unit("Geçici 1") == "Geçici 1"
    # a repeated number: a suffix without a space
    assert article_unit("4 (2)") == "m.4-2"
    assert article_unit("Geçici 1 (2)") == "Geçici 1-2"


def test_broken_text_is_seen_by_its_function_words() -> None:
    assert looks_broken("xq zr " * 60)
    assert not looks_broken("Bu madde ve bu fıkra ile ilgili olarak işveren " * 10)
    assert not looks_broken("xq zr")  # too few words to tell
