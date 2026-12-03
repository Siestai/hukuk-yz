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
TABLE_LAWS = ("2829", "3713", "4447", "5953", "6098", "6331", "6735", "854")
# Dates a table gives as a rule or in words, not as a date: (statute, law, date) -> its wording.
WORDED = {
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


# Dates the 506 list gives as a rule, computed from it ("hesaplanmış"): (law, date) -> its wording.
WORDED_506 = {
    ("4958", date(2003, 9, 1)): "86 Yayımını takip eden ay başından itibaren",
    ("4958", date(2004, 2, 6)): "96 Yayımı tarihinden altı ay sonra",
    ("4842", date(2003, 5, 1)): "33,34 24/4/2003 tarihini izleyen aybaşında",
    ("5458", date(2006, 4, 1)): "4/3/2006 tarihini takip eden ayın ilk gününde",
}


def test_dates_entered_for_506_are_in_its_list() -> None:
    """Every 506 article date under an amending act, and that act's number, appears in the list
    printed at the end of the 506 text (mevzuat.gov.tr), RG-sourced rows included."""
    table = _table("506")
    entries = [
        (act.law, exc.yururluk)
        for act in load_acts().acts.values()
        if act.law != "506"
        for exc in act.exceptions
        if exc.statute == "506" and exc.yururluk
    ]
    assert len(entries) > 100
    for law, day in entries:
        cell = law.replace("KHK-", "KHK/")
        assert re.search(rf"(?<!\d){re.escape(cell)}(?!\d)", table), law
        worded = WORDED_506.get((law, day))
        if worded:
            assert _norm(worded) in table, (law, day)
        else:
            assert re.search(_dmy(day), table), (law, day)


# Resmî Gazete date and issue of the acts checked against the RG itself (task 27f).
RG_CHECKED = {
    ("4958", date(2003, 7, 29)): (date(2003, 8, 6), "25191"),
    ("KHK-674", date(2016, 8, 15)): (date(2016, 9, 1), "29818 (2. Mükerrer)"),
    ("KHK-674", date(2016, 7, 15)): (date(2016, 9, 1), "29818 (2. Mükerrer)"),  # alias
    ("AYM", date(2009, 6, 18)): (date(2009, 11, 26), "27418"),
    ("6462", date(2013, 4, 25)): (date(2013, 5, 3), "28636"),
}


def test_rg_checked_acts_carry_the_rg_date_and_issue() -> None:
    acts = load_acts().acts
    for key, rg in RG_CHECKED.items():
        assert (acts[key].rg_tarihi, acts[key].rg_sayisi) == rg, key
