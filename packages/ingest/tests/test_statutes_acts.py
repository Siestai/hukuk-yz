import re
import tomllib
from datetime import date
from pathlib import Path

import pytest

from hukuk_ingest.statutes.acts import load_acts, parse_acts

FIXTURE = """
[[act]]
law = "6552"
kabul_tarihi = 2014-09-10
rg_tarihi = 2014-09-11
rg_sayisi = "29116"
yururluk = 2014-09-11
source_url = "https://example.test/6552"

[[act.exception]]
statute = "5510"
article = "Geçici 4"
scope = "birinci fıkra"
yururluk = 2015-04-01
source = "dipnot"

[[act]]
law = "6552"
kabul_tarihi = 2014-09-16
yururluk = 2014-09-17
source_url = "https://example.test/6552-b"

[[act]]
law = "KHK-665"
kabul_tarihi = 2011-10-11
"""


def test_registry_lookup_by_law_and_kabul_date(tmp_path: Path) -> None:
    path = tmp_path / "acts.toml"
    path.write_text(FIXTURE, encoding="utf-8")
    reg = load_acts(path)
    assert len(reg.acts) == 3  # one law with two kabul dates keeps both entries
    assert reg.get("6552", date(2014, 9, 10)).yururluk == date(2014, 9, 11)  # type: ignore[union-attr]
    assert reg.get("6552", date(2014, 9, 16)).yururluk == date(2014, 9, 17)  # type: ignore[union-attr]
    assert reg.get("6552", date(2000, 1, 1)) is None
    assert [a.law for a in reg.without_yururluk()] == ["KHK-665"]


def test_effective_dates_prefer_the_article_exception(tmp_path: Path) -> None:
    reg = parse_acts(tomllib.loads(FIXTURE))
    kabul = date(2014, 9, 10)
    assert reg.effective_dates("6552", kabul, "5510", "Geçici 4") == (
        {date(2015, 4, 1)},
        "exception",
    )
    assert reg.effective_dates("6552", kabul, "5510", "18") == ({date(2014, 9, 11)}, "act")
    assert reg.effective_dates("6552", kabul, "4857", "Geçici 4") == ({date(2014, 9, 11)}, "act")
    assert reg.effective_dates("KHK-665", date(2011, 10, 11), "4857", "1") is None
    assert reg.effective_dates("1111", kabul, "4857", "1") is None


@pytest.mark.parametrize(
    "toml",
    [
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-10\nyururluk = 2014-09-11\n',  # no source_url
        "[[act]]\nkabul_tarihi = 2014-09-10\n",  # no law
        '[[act]]\nlaw = "1"\nkabul_tarihi = "2014-09-10"\n',  # not a TOML date
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-10\n' * 2,
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-10\nsource_url = "x"\n'
        '[[act.exception]]\nstatute = "1"\narticle = "2"\nyururluk = 2015-01-01\n',  # no source
    ],
)
def test_invalid_registry_is_rejected(toml: str) -> None:
    with pytest.raises(ValueError):
        parse_acts(tomllib.loads(toml))


PARTIAL = """
[[act]]
law = "6552"
kabul_tarihi = 2014-09-10
rg_tarihi = 2014-09-11
yururluk = 2014-09-11
source_url = "https://example.test/6552"

[[act.exception]]
statute = "4857"
article = "41"
scope = "onuncu fıkra"
yururluk = 2015-01-01
partial = true
source = "tablo"

[[act.exception]]
statute = "5510"
article = "6"
scope = "ödeme dönemi başında"
source = "tablo"

[[act]]
law = "6552"
kabul_tarihi = 2014-09-16
alias_of = 2014-09-10
"""


def test_partial_exception_adds_its_date_to_the_acts() -> None:
    reg = parse_acts(tomllib.loads(PARTIAL))
    assert reg.effective_dates("6552", date(2014, 9, 10), "4857", "41") == (
        {date(2014, 9, 11), date(2015, 1, 1)},
        "partial",
    )


def test_exception_without_a_date_makes_the_article_unknown() -> None:
    reg = parse_acts(tomllib.loads(PARTIAL))
    assert reg.effective_dates("6552", date(2014, 9, 10), "5510", "6") is None
    assert reg.effective_dates("6552", date(2014, 9, 10), "5510", "7") == (
        {date(2014, 9, 11)},
        "act",
    )


def test_alias_takes_everything_from_its_target() -> None:
    reg = parse_acts(tomllib.loads(PARTIAL))
    alias = reg.get("6552", date(2014, 9, 16))
    assert alias is not None and alias.yururluk == date(2014, 9, 11)
    assert reg.effective_dates("6552", date(2014, 9, 16), "4857", "41") == reg.effective_dates(
        "6552", date(2014, 9, 10), "4857", "41"
    )


@pytest.mark.parametrize(
    "extra",
    [
        # kabul after the Resmî Gazete date and not an alias
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-16\nrg_tarihi = 2014-09-11\n',
        # alias of something that does not exist
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-16\nalias_of = 2014-09-10\n',
        # alias with data of its own
        '[[act]]\nlaw = "6552"\nkabul_tarihi = 2014-09-17\nalias_of = 2014-09-10\n'
        'yururluk = 2014-09-12\nsource_url = "u"\n',
        # partial without a scope
        '[[act]]\nlaw = "1"\nkabul_tarihi = 2014-09-01\nyururluk = 2014-09-02\n'
        'source_url = "u"\n[[act.exception]]\nstatute = "1"\narticle = "2"\n'
        'yururluk = 2015-01-01\npartial = true\nsource = "s"\n',
    ],
)
def test_registry_rejects_inconsistent_entries(extra: str) -> None:
    with pytest.raises(ValueError):
        parse_acts(tomllib.loads(PARTIAL + extra))


RG = "https://www.resmigazete.gov.tr/"


def test_an_exception_read_from_a_statutes_text_links_that_text() -> None:
    """An exception sourced from an article of a statute's own text ("6331 md. 38") names the
    URL of that text: the act's `source_url` may be another law's table (6331 sits under the
    4857 table)."""
    for act in load_acts().acts.values():
        for exc in act.exceptions:
            if exc.source.startswith(RG):
                # the amending act's own in-force article, on the act's Resmî Gazete page
                assert exc.source.split()[0] == act.source_url, (act.law, exc.source)
                continue
            if " md. " not in exc.source:
                continue
            own = f"/1.5.{exc.statute}.pdf"
            assert own in (act.source_url or "") or exc.source.startswith("https://"), (
                act.law,
                exc.statute,
                exc.article,
            )
            if exc.source.startswith("https://"):
                assert exc.source.split()[0].endswith(own), exc.source


TABLES = Path(__file__).parent / "fixtures" / "statutes" / "inforce_tables"
TABLE_LAWS = ("2829", "3713", "4447", "5510", "5953", "6098", "6331", "6735", "854")
# Dates a table gives as a rule or in words, not as a date: (statute, law, date) -> its wording.
WORDED = {
    ("5510", "KHK-690", date(2017, 5, 1)): "29/4/2017 tarihini izleyen aybaşında",
    ("5510", "7161", date(2019, 2, 1)): "81inci madde yayımını izleyen aybaşından itibaren",
    ("5510", "AYM", date(2020, 11, 14)): "Yayımı tarihi olan 14/2/2020 tarihinden başlayarak "
    "dokuz ay sonra",
    ("854", "KHK-698", date(2018, 7, 9)): "andiçerek göreve başladığı tarihte",
    ("4447", "5838", date(2009, 3, 1)): "28/2/2009 tarihini izleyen aybaşında",
    ("4447", "7252", date(2020, 8, 1)): "Geçici Madde 26 ile ilgili değişiklik yayımı tarihini "
    "takip eden ayın başında",
    ("4447", "7256", date(2020, 12, 1)): "Geçici Madde 28 yayımı tarihini takip eden ayın başında",
}


def _norm(text: str) -> str:
    """Whitespace collapsed and a date glued to the next cell (`12/7/20126455`) split from it."""
    return " ".join(re.sub(r"(\d{1,2}/\d{1,2}/\d{4})", r" \1 ", text).split())


def _table(number: str) -> str:
    """The in-force table printed at the end of a law's consolidated text (mevzuat.gov.tr)."""
    return _norm((TABLES / f"{number}.txt").read_text(encoding="utf-8"))


def _dmy(day: date) -> str:
    return rf"(?<![\d/]){day.day}/{day.month}/{day.year}(?!\d)"


def _table_entries(number: str) -> list[tuple[str, date, date]]:
    """(law, kabul, in-force date) of every registry entry read from the table of `number`."""
    found = []
    for act in load_acts().acts.values():
        if act.note.startswith(f"yürürlük tablosu ({number} güncel metin)") and act.yururluk:
            found.append((act.law, act.kabul_tarihi, act.yururluk))
        found += [
            (act.law, act.kabul_tarihi, exc.yururluk)
            for exc in act.exceptions
            if exc.statute == number
            and exc.source == f"yürürlük tablosu: {number} güncel metin"
            and exc.yururluk
        ]
    return found


@pytest.mark.parametrize("number", TABLE_LAWS)
def test_dates_read_from_a_law_s_in_force_table_are_in_that_table(number: str) -> None:
    table = _table(number)
    for law, kabul, day in _table_entries(number):
        if law == "AYM":
            assert "Anayasa Mahkemesi" in table and re.search(_dmy(kabul), table), (law, kabul)
        else:
            cell = law.replace("KHK-", "KHK/")
            assert re.search(rf"(?<!\d){re.escape(cell)}(?!\d)", table), (law, kabul)
        worded = WORDED.get((number, law, day))
        if worded:
            assert _norm(worded) in table, (law, day)
        else:
            assert re.search(_dmy(day), table), (law, kabul, day)


def test_every_in_force_table_has_entries() -> None:
    # 6735: its one row (KHK/703, 9/7/2018) matches the date already registered.
    assert {n for n in TABLE_LAWS if _table_entries(n)} == set(TABLE_LAWS) - {"6735"}


# The rows of the list at the end of the 506 text (fixture `inforce_tables/506.txt`), per act that
# has 506 exceptions: (articles cell, date cell), copied from the fixture. The first row follows
# the act's number; the others follow in order. An empty articles cell: one date for all articles.
ROWS_506: dict[str, list[tuple[str, str]]] = {
    "1186": [("", "1/3/1969")],
    "1517": [("", "19/2/1972")],
    "1753": [("", "2/7/1973")],
    "1912": [("Madde 96, Geçici Madde 1, 2, 3", "1/7/1974"), ("Diğer Maddeleri", "1/7/1975")],
    "2100": [("", "24/11/1977")],
    "2167": [("Ek Madde 7, 8 ve Geçici Madde 18", "1/7/1978"), ("Diğer maddeleri", "11/7/1978")],
    "2422": [
        ("Madde 1,2,3,4,6,8,10,11,12,13,15,16 Geçici Madde 3, 4,9", "1/4/1981"),
        ("Madde 5, 7, 9", "1/1/1982"),
        ("Diğer Maddeleri", "1/3/1981"),
    ],
    "2564": [
        ("Madde 2", "1/1/1982"),
        ("Madde 3, ile eklenen Ek Madde 1", "1/2/1982"),
        ("Diğer Maddeleri", "15/12/1981"),
    ],
    "2795": [("Madde 1", "1/2/1983"), ("Diğer Maddeleri", "1/1/1983")],
    "2934": [
        ("Madde 1, 2, Geçici Madde 1, 310", "1/1/1984"),  # "310": geçici 3 + footnote 10
        ("Madde 4", "1/1/1985"),
        ("Diğer Maddeleri", "26/10/1983"),
    ],
    "3168": [("Madde 4, 7 Geçici Madde 411", "1/5/1985"), ("Diğer maddeleri", "27/3/1985")],
    "3279": [("", "6/5/1986")],
    "3395": [
        ("8 inci ve 13 üncü Maddeler", "9/7/1987 tarihini takip eden dönem başında"),
        ("Diğer Maddeler", "9/7/1987"),
    ],
    "3522": [("", "29/12/1988 tarihinden geçerli olmak üzere 24/2/1989")],
    "3702": [("", "1/1/1991 tarihinden geçerli olmak üzere 22/3/1991")],
    "3786": [("", "14/3/1992")],
    "3917": [("", "8/12/1993")],
    "3995": [("", "7/6/1994")],
    "KHK-572": [("", "6/6/1997")],
    "4410": [("", "18/7/1999")],
    "KHK-578": [("", "30/9/1999")],
    "4759": [("", "1/6/2002")],
    "4842": [("33,34", "24/4/2003 tarihini izleyen aybaşında"), ("32", "24/4/2003")],
    "4958": [
        (
            "3, 8, 18, 23, 24, 26, 32, 43, 46, 49, 53, 60, 68, 69, 71, 79, 85, 93, 95, 104, 106, "
            "110, 121, 129, 130, 135, 140, Ek Madde 3, Ek Madde 15, Ek Madde 43, Ek Madde 44, "
            "Ek Madde 45, Ek Madde 46, Ek Madde 47, Geçici Madde 86, Geçici Madde 87",
            "Yayımı tarihi (6/8/2003)",
        ),
        ("2, 77", "1/1/2004 tarihinden itibaren"),
        ("80", "Ayın sonundan itibaren"),
        ("86", "Yayımını takip eden ay başından itibaren"),
        ("96", "Yayımı tarihinden altı ay sonra"),
    ],
    "5035": [("Geçici Madde 88", "2/1/2004")],
    "5073": [
        ("a) 37 nci maddesi", "28/1/2004 tarihinde,"),
        (
            "b) 78 inci maddesinin birinci fıkrası",
            "1/1/2004 tarihinden geçerli olmak üzere yayımı tarihi olan 28/1/2004 tarihinden "
            "itibaren,",
        ),
        ("c) Ek 3 üncü maddesi", "1/2/2004 tarihinde,"),
        ("d) 79 uncu ve ek 42 nci maddesi", "1/5/2004 tarihinde,"),
        (
            "e) Geçici Madde 89 ve 90",
            "1/1/2004 tarihinden geçerli olmak üzere 28/1/2004 tarihinde yürürlüğe girer.",
        ),
    ],
    "5198": [
        ("85 inci madde", "6/7/2004 tarihini takip eden aybaşında"),
        ("8, 79, 80, 83, 117, 118, 120, 121, 140 ve Ek Madde 48", "6/7/2004"),
        ("78 inci madde", "1/7/2004"),
    ],
    "5264": [("32, Ek Madde 49", "11/12/2004")],
    "5378": [("Ek Madde 37", "1/6/2006")],
    "5386": [("121 ve Geçici Madde 91", "9/7/2005")],
    "5454": [("140, Ek Madde 24 ve Geçici Madde 92", "15/2/2006")],
    "5458": [("80, Ek Madde 50", "4/3/2006 tarihini takip eden ayın ilk gününde")],
    "5561": [("26 ve Geçici Madde 93", "18/10/2006 tarihinden geçerli olmak üzere 16/12/2006")],
    "5698": [("58, 63", "23/10/2007")],
}
# Acts whose list rows give the amending act's own article numbers, not 506's: the exception's
# `scope` names them ("2422 md. 9", "1912/3"), or says "diğer" for the "Diğer maddeleri" row.
OWN_NUMBERS_506 = {"1912", "2422", "2564", "2795", "2934", "3168", "3395", "4842"}
# The list misprints the article: (act, 506 article) -> what the row says (RG md. 1: 506 md. 66).
LIST_READS_506 = {("5561", "66"): "26"}
# Exceptions the list has no row for, read from the act's own RG text: their date is the RG date.
NOT_IN_LIST_506 = {("5073", "60")}  # RG md. 17, 18 (h): yayımı tarihinde; row a) names only 37
# Date cells given as a rule, computed ("hesaplanmış"): (act, date cell) -> the date entered.
WORDED_506 = {
    ("4958", "Yayımını takip eden ay başından itibaren"): date(2003, 9, 1),  # RG 6/8/2003
    ("4958", "Yayımı tarihinden altı ay sonra"): date(2004, 2, 6),
    ("4842", "24/4/2003 tarihini izleyen aybaşında"): date(2003, 5, 1),
    ("5458", "4/3/2006 tarihini takip eden ayın ilk gününde"): date(2006, 4, 1),
}
_WORDED_CELL = re.compile(r"takip eden|izleyen|sonra|sonundan")
_ITEM = re.compile(r"Geçici Madde|Ek Madde|\b[Ee]k\b|\bMadde\b|\d+")
_PREFIX = {"Geçici Madde": "Geçici ", "Ek Madde": "Ek ", "Ek": "Ek ", "ek": "Ek ", "Madde": ""}


def _items(cell: str) -> set[str]:
    """Article numbers of a list cell, in the registry's form ("12", "Ek 3", "Geçici 86")."""
    found, prefix = set(), ""
    for m in _ITEM.finditer(cell):
        if m.group().isdigit():
            found.add(prefix + m.group())
        else:
            prefix = _PREFIX[m.group()]
    return found


def _rows_506(table: str, law: str) -> list[tuple[str, str]]:
    """The act's rows, checked against the fixture: the first row right after the act's number,
    each next one after it with no other act's number in between."""
    rows = ROWS_506[law]
    first = _norm(f"{law.replace('KHK-', 'KHK/')} {rows[0][0]} {rows[0][1]}")
    m = re.search(rf"(?<![\d/]){re.escape(first)}", table)
    assert m, first
    end = m.end()
    for cells in rows[1:]:
        row = _norm(" ".join(cells))
        at = table.find(row, end)
        assert at >= 0, (law, row)
        assert not re.search(r"(?<![\d/])(?:KHK/)?\d{4}(?![\d/])", table[end:at]), (law, row)
        end = at + len(row)
    return [(_norm(items), _norm(when)) for items, when in rows]


def _row_of(law: str, article: str, scope: str, rows: list[tuple[str, str]]) -> tuple[str, str]:
    """The list row an exception comes from: the row naming the cited article (the act's own
    numbers for OWN_NUMBERS_506, from `scope`), the act's "Diğer" row when `scope` says so (the
    cited numbers then on no other row), or an act's one row that names no article."""
    if law in OWN_NUMBERS_506:
        head = re.sub(rf"(?<!\d){law}(?!\d)", "", scope.split(":")[0])
        cited = set(re.findall(r"\d+", head))
    else:
        cited = {LIST_READS_506.get((law, article), article)}
    other = [r for r in rows if "iğer" in r[0]]
    if other and "diğer" in scope.lower():
        assert len(other) == 1, (law, article)
        listed = set().union(*(_items(r[0]) for r in rows if r is not other[0]))
        assert not cited & listed, (law, article, cited & listed)
        return other[0]
    assert cited, (law, article, scope)
    found = [r for r in rows if "iğer" not in r[0] and cited <= _items(r[0])]
    if not found and len(rows) == 1 and not _items(rows[0][0]):
        found = rows
    assert len(found) == 1, (law, article, cited, found)
    return found[0]


def test_dates_entered_for_506_are_on_their_own_list_row() -> None:
    """Every 506 exception under an amending act sits on its own row of the list printed at the
    end of the 506 text (mevzuat.gov.tr): the act's number, the article and the date on the same
    row, RG-sourced rows included."""
    table = _table("506")
    n = 0
    for act in load_acts().acts.values():
        if act.alias_of:
            continue
        for exc in act.exceptions:
            if exc.statute != "506" or act.law == "506" or exc.yururluk is None:
                continue
            n += 1
            if (act.law, exc.article) in NOT_IN_LIST_506:
                assert exc.source.startswith(RG) and exc.yururluk == act.rg_tarihi, exc
                continue
            assert act.law in ROWS_506, act.law
            _items_cell, when = _row_of(act.law, exc.article, exc.scope, _rows_506(table, act.law))
            if _WORDED_CELL.search(when) and "geçerli" not in when:
                assert WORDED_506.get((act.law, when)) == exc.yururluk, (act.law, exc, when)
            else:
                assert re.search(_dmy(exc.yururluk), when), (act.law, exc.article, when)
    assert n > 100


def test_506_rows_parse_into_articles() -> None:
    assert _items("Madde 96, Geçici Madde 1, 2, 3") == {"96", "Geçici 1", "Geçici 2", "Geçici 3"}
    assert _items("d) 79 uncu ve ek 42 nci maddesi") == {"79", "Ek 42"}
    assert _items("c) Ek 3 üncü maddesi") == {"Ek 3"}
    assert _items("8 inci ve 13 üncü Maddeler") == {"8", "13"}


# Resmî Gazete date and issue of the acts checked against the RG itself (task 27f).
RG_CHECKED = {
    ("4958", date(2003, 7, 29)): (date(2003, 8, 6), "25191"),
    ("KHK-674", date(2016, 8, 15)): (date(2016, 9, 1), "29818 (2. Mükerrer)"),
    ("KHK-674", date(2016, 7, 15)): (date(2016, 9, 1), "29818 (2. Mükerrer)"),  # alias
    ("AYM", date(2009, 6, 18)): (date(2009, 11, 26), "27418"),
    ("6462", date(2013, 4, 25)): (date(2013, 5, 3), "28636"),
    # task 27g: the acts that changed 5510 after its 24.11.2025 snapshot (RG pages, 3/12/2026)
    ("7566", date(2025, 12, 4)): (date(2025, 12, 19), "33112"),
    ("7571", date(2025, 12, 24)): (date(2025, 12, 25), "33118"),
    ("7573", date(2026, 1, 23)): (date(2026, 1, 29), "33152"),
    ("7577", date(2026, 4, 2)): (date(2026, 4, 17), "33227"),
    ("7578", date(2026, 4, 22)): (date(2026, 5, 1), "33240"),
    ("7590", date(2026, 7, 24)): (date(2026, 7, 31), "33326"),
    ("7594", date(2026, 8, 9)): (date(2026, 8, 18), "33344"),
    ("7598", date(2026, 11, 18)): (date(2026, 11, 28), "33444"),
}


def test_rg_checked_acts_carry_the_rg_date_and_issue() -> None:
    acts = load_acts().acts
    for key, rg in RG_CHECKED.items():
        assert (acts[key].rg_tarihi, acts[key].rg_sayisi) == rg, key


# Task 27g: the acts that changed 5510 after its 24.11.2025 snapshot; the last rows of the 5510
# table, in this order.
LATE_5510 = ("7566", "7571", "7573", "7577", "7578", "7590", "7594", "7598")


def _late_5510_rows() -> dict[str, str]:
    """The row of each act of `LATE_5510` in the 5510 table: from the line that starts with its
    number up to the line that starts with the next act's."""
    lines = (TABLES / "5510.txt").read_text(encoding="utf-8").splitlines()
    starts = [
        next(i for i, line in enumerate(lines) if re.match(rf"{law}(?!\d)", line))
        for law in LATE_5510
    ]
    ends = [*starts[1:], len(lines)]
    return {
        law: _norm("\n".join(lines[s:e])) for law, s, e in zip(LATE_5510, starts, ends, strict=True)
    }


def _cell(article: str) -> str:
    """`Ek 24` -> `Ek Madde 24`, as the table writes it."""
    return re.sub(r"^(Ek|Geçici) ", r"\1 Madde ", article)


_LATE_ITEM = r"(?:(?:Ek|Geçici) Madde )?\d+(?![\d/])"
_LATE_CELL = re.compile(rf"({_LATE_ITEM}(?:, {_LATE_ITEM})*) (.+)")
_ENDS_WITH_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{4}\)?$")

# Worded date cells of the late 5510 rows that date an exception: (act, cell as `_norm` gives it)
# -> date entered.
WORDED_LATE_5510 = {
    ("7566", "2026 yılı Ocak ayı başında ( 1/1/2026 )"): date(2026, 1, 1),
    (
        "7573",
        "1/1/2026 tarihinden itibaren uygulanmak üzere yayımı tarihinde ( 29/1/2026 )",
    ): date(2026, 1, 1),
}


def _late_5510_cells(law: str) -> list[tuple[list[str], str]]:
    """The (articles, date cell) pairs of the act's row in the 5510 table (see
    `_late_5510_rows`). A pair closes on the line that ends with a date; its articles are the
    comma-separated list it starts with, the rest is the date cell."""
    lines = (TABLES / "5510.txt").read_text(encoding="utf-8").splitlines()
    starts = [
        next(i for i, line in enumerate(lines) if re.match(rf"{act}(?!\d)", line))
        for act in LATE_5510
    ]
    k = LATE_5510.index(law)
    row = lines[starts[k] : starts[k + 1] if k + 1 < len(starts) else len(lines)]
    row[0] = row[0][len(law) :]
    cells: list[tuple[list[str], str]] = []
    buf: list[str] = []
    for line in row:
        buf.append(line)
        if _ENDS_WITH_DATE.search(line.strip()):
            m = _LATE_CELL.fullmatch(_norm(" ".join(buf)))
            assert m, (law, buf)
            cells.append((m[1].split(", "), m[2]))
            buf = []
    assert cells and not _norm(" ".join(buf)), (law, buf)
    return cells


def test_late_5510_rows_split_into_cells() -> None:
    assert _late_5510_cells("7590") == [
        (["81"], "1/8/2026"),
        (
            ["Ek Madde 19"],
            "2026 yılı Temmuz ayı ödeme döneminden itibaren uygulanmak üzere yayımı tarihinde "
            "( 31/7/2026 )",
        ),
    ]
    cells = _late_5510_cells("7566")
    assert [(len(items), when) for items, when in cells] == [
        (1, "19/12/2025"),
        (10, "1/1/2026"),
        (6, "2026 yılı Ocak ayı başında ( 1/1/2026 )"),
    ]
    assert "Geçici Madde 31" in cells[1][0] and "Ek Madde 9" in cells[2][0]


def test_late_5510_acts_follow_their_row_and_rg_page() -> None:
    """Every date entered for a 5510 article under the acts after the 24.11.2025 snapshot (and the
    act's own date) stands in that act's row of the 5510 table, with the article; the act cites
    its own Resmî Gazete page."""
    rows = _late_5510_rows()
    acts = {a.law: a for a in load_acts().acts.values() if a.law in LATE_5510}
    assert set(acts) == set(LATE_5510)
    for law, act in acts.items():
        row = rows[law]
        cells = _late_5510_cells(law)
        assert act.yururluk and re.search(_dmy(act.yururluk), row), law
        rg = act.rg_tarihi
        assert rg and (law, act.kabul_tarihi) in RG_CHECKED, law
        assert act.source_url and act.source_url.startswith(
            f"{RG}eskiler/{rg.year}/{rg.month:02d}/{rg:%Y%m%d}-"
        ), law
        for exc in act.exceptions:
            if exc.statute != "5510":
                continue
            # the article's own cell, and the date printed in that cell (not elsewhere in the row)
            dated = [when for items, when in cells if _cell(exc.article) in items]
            assert len(dated) == 1, (law, exc.article, dated)
            when = dated[0]
            if (law, when) in WORDED_LATE_5510:
                assert WORDED_LATE_5510[(law, when)] == exc.yururluk, (law, exc.article, when)
            else:
                assert exc.yururluk and re.fullmatch(_dmy(exc.yururluk), when), (
                    law,
                    exc.article,
                    when,
                )
            assert exc.source == "yürürlük tablosu: 5510 güncel metin", (law, exc.article)


def test_7566_keeps_the_4447_date_and_dates_the_5510_articles() -> None:
    act = load_acts().get("7566", date(2025, 12, 4))
    assert act is not None
    by_article = {(e.statute, e.article): e.yururluk for e in act.exceptions}
    assert by_article[("4447", "Geçici 35")] == date(2025, 12, 19)
    assert by_article[("5510", "82")] == date(2026, 1, 1)  # 7566 md. 24, RG md. 38 (b)
    assert act.yururluk == date(2025, 12, 19)  # RG md. 38 (e): Geçici 110
