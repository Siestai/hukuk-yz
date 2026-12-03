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
