"""The search lists of the laws and the laws a text names (task 27e)."""

from datetime import date

import pytest

from hukuk_models.statute_groups import (
    CORE_LAWS,
    in_default_search,
    is_core,
    law_entry,
    named_group,
    named_group_law,
    named_laws,
    question_dates,
    repealed_after,
    statute_group,
)


def test_the_core_list_is_the_laws_every_earlier_task_was_measured_on() -> None:
    assert CORE_LAWS == {"1475", "4857", "5510", "6356", "7036"}


@pytest.mark.parametrize(
    ("number", "named", "as_of", "group"),
    [
        ("4857", set(), None, "statute"),
        ("4857", {"4857"}, None, "statute"),  # a core law named stays core
        ("6098", set(), None, "statute_related"),
        ("6098", {"6098"}, None, "statute:6098"),
        ("9999", set(), None, "statute_related"),  # a law not registered yet: a later law
        ("506", set(), None, None),
        ("506", set(), date(2024, 1, 1), None),
        ("506", set(), date(2008, 10, 1), None),  # the day of the repeal: out
        ("506", set(), date(2008, 9, 30), "statute_related"),
        ("506", {"506"}, None, "statute:506"),
    ],
)
def test_the_list_of_a_law(
    number: str, named: set[str], as_of: date | None, group: str | None
) -> None:
    assert statute_group(number, named=named, as_of=as_of) == group


def test_only_506_is_repealed_and_an_unknown_law_is_in_force() -> None:
    assert law_entry("506").repealed_on == date(2008, 10, 1)
    assert law_entry("9999").repealed_on is None and not is_core("9999")
    assert in_default_search("6098", None) and not in_default_search("506", None)


def test_a_named_list_key_names_its_law() -> None:
    assert named_group_law(named_group("6098")) == "6098"
    assert named_group_law("statute_related") is None


@pytest.mark.parametrize(
    ("text", "laws"),
    [
        ("Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu m.28", ["5510"]),
        ("SOSYAL SİGORTALAR VE GENEL SAĞLIK SİGORTASI KANUNU", ["5510"]),
        ("506 sayılı Sosyal Sigortalar Kanunu'nun 60. maddesi", ["506"]),
        ("Sosyal Sigortalar Kanununa göre", ["506"]),
        ("Borçlar Kanunu 438. madde", ["6098"]),
        ("Türk Borçlar Kanunu’nun 438. maddesi", ["6098"]),
        ("TBK m.438", ["6098"]),
        ("4857 sayılı İş Kanunu", ["4857"]),
        ("İş Kanunu'nun 17. maddesi", ["4857"]),
        ("Deniz İş Kanunu m.20 ve İş Kanunu m.17", ["854", "4857"]),
        ("Basın İş Kanunu", ["5953"]),
        ("İş Sağlığı ve Güvenliği Kanunu", ["6331"]),
        ("Sendikalar ve Toplu İş Sözleşmesi Kanunu", ["6356"]),
        ("506 m.70 ve 5510 m.28", ["506", "5510"]),
        ("6098 SK m. 438", ["6098"]),
        ("4447 s. Kanun", ["4447"]),
        # A number written as a law right before a name: the number wins, the name is not
        # matched apart (review of 27e), also for a law not loaded.
        ("5510 sayılı Sosyal Sigortalar Kanunu", ["5510"]),
        ("5510 sayılı Sosyal Sigortalar Kanunu ve 506 sayılı Kanun", ["5510", "506"]),
        ("818 sayılı Borçlar Kanunu m.332", ["818"]),
        ("4857 sayılı İş Kanunu ve Borçlar Kanunu", ["4857", "6098"]),
        # An ASCII "I" typed for "İ".
        ("IŞ KANUNU m.17", ["4857"]),
        ("SOSYAL SIGORTALAR KANUNU", ["506"]),
        ("SOSYAL SIGORTALAR VE GENEL SAĞLIK SIGORTASI KANUNU", ["5510"]),
        ("DENIZ IŞ KANUNU", ["854"]),
        # Not a law of the knowledge base, or not written as a law.
        ("2020/8 sayılı Genelge", []),
        ("3245 sayılı Cumhurbaşkanı Kararı", []),
        ("818 sayılı Kanun", []),  # not loaded and no name: not a law of the knowledge base
        ("506 gün prim", []),
        ("İşten çıkarıldım, tazminat alır mıyım?", []),
    ],
)
def test_the_laws_a_text_names(text: str, laws: list[str]) -> None:
    assert named_laws(text) == laws


TODAY = date(2026, 12, 3)
Y2005 = date(2005, 1, 1)


@pytest.mark.parametrize(
    ("text", "dates"),
    [
        # Full dates (task 27e2).
        ("12.03.2005 tarihinde kaza", [date(2005, 3, 12)]),
        ("12/03/2005 tarihinde kaza", [date(2005, 3, 12)]),
        ("12 Mart 2005 günü kaza", [date(2005, 3, 12)]),
        ("12 MART 2005'te kaza", [date(2005, 3, 12)]),  # the year is the date's, not 1.1.
        ("1 Ağustos 2007’de", [date(2007, 8, 1)]),
        ("31.02.2005 tarihinde", []),  # no such day
        # Years with Turkish year context: a year is its first day.
        ("2005 yılında iş kazası", [Y2005]),
        ("2005 yılı içinde", [Y2005]),
        ("2005 YILINDA", [Y2005]),
        ("2005 senesinde", [Y2005]),
        ("2005'te", [Y2005]),
        ("2005’te", [Y2005]),
        ("2005'de", [Y2005]),
        ("2005’den önce", [Y2005]),
        ("2005 'ten bu yana", [Y2005]),
        ("1999-2005 arası çalıştım", [date(1999, 1, 1), Y2005]),
        ("1999 – 2005 yılları arasında", [date(1999, 1, 1), Y2005]),
        ("2010 yılında ve 2005 yılında", [date(2010, 1, 1), Y2005]),
        ("2007 ile 2010 yılları arasında", [date(2007, 1, 1), date(2010, 1, 1)]),
        ("2007 ve 2010 yıllarında", [date(2007, 1, 1), date(2010, 1, 1)]),
        ("2007 İLE 2010 YILLARI ARASINDA", [date(2007, 1, 1), date(2010, 1, 1)]),
        # A month and year: the month's first day.
        ("Mart 2005 ayında kaza", [date(2005, 3, 1)]),
        ("Mart 2005'te kaza", [date(2005, 3, 1)]),
        ("2005 Mart ayında kaza", [date(2005, 3, 1)]),
        ("2005 yılı Mart ayında", [Y2005]),  # the year phrase; min() is the same
        ("ocak 2005", [date(2005, 1, 1)]),
        # Not dates: law numbers, genelge / decision numbers, articles, amounts, bare numbers.
        ("5510 sayılı Kanun", []),
        ("2022 sayılı Kanun", []),
        ("2016/21 sayılı Genelge", []),
        ("Yargıtay 9. HD E. 2006/121 K. 2007/15", []),
        ("506 sayılı Kanun m.2005", []),
        ("2005 TL ücret", []),
        ("2.005 TL", []),
        ("2005,50 TL", []),
        ("2005 gün prim", []),
        ("2005/1 yılı", []),
        ("2005 yıllık izin ücreti", []),
        ("2007 ve 2010 TL", []),
        # A year after today is left out.
        ("2030 yılında emekli olacağım", []),
        ("12.03.2027 tarihinde", []),
    ],
)
def test_the_dates_a_question_writes(text: str, dates: list[date]) -> None:
    assert question_dates(text, TODAY) == dates


def test_the_repealed_laws_in_force_on_a_day() -> None:
    assert repealed_after(Y2005) == ["506"]
    assert repealed_after(date(2008, 9, 30)) == ["506"]
    assert repealed_after(date(2008, 10, 1)) == []
