"""Registry of the statutes `hukuk-ingest statutes` reads: which files belong to a law, its name,
and its own entry in `amending_acts.toml` (the original in-force date).

A law that is not listed here is never picked up from the archive. A law listed here is also
listed in `hukuk_models.statute_groups.LAW_REGISTRY`, which says the search list it is in (core,
added later, repealed; task 27e)."""

import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Law:
    number: str
    name: str  # official title; written to the record instead of the title parsed from the file
    kabul_tarihi: date  # (number, kabul_tarihi) is the law's own entry in amending_acts.toml
    file_pattern: str = ""  # regex searched in the file name; default: the number standing alone
    # Non-empty: the law is repealed except for these articles, and only they are kept (the
    # source prints the rest as range stubs such as `Madde 15-110- (Mülga: ...)`).
    only_articles: tuple[str, ...] = ()
    # The timelines of 4857 and 5510 were reviewed as parser version 1 produced them, so the
    # rules added for the single-snapshot laws are off for them: their output must not change.
    # With the rules on, the in-force table printed at the end of the text is cut off, and an
    # amendment recorded only in a footnote dates the snapshot and the start of the first version.
    legacy_rules: bool = False
    # The document legal status (task 27b, `documents.status`) is read from the file name and the
    # head of the text and written to the record. Off for the laws registered before it, whose
    # output must not change (the 1475 file name says "mülga" for a law whose article 14 is in
    # force; its record keeps no status).
    status_from_file: bool = False

    def matches(self, file_name: str) -> bool:
        pattern = self.file_pattern or rf"(?<!\d){self.number}(?!\d)"
        return re.search(pattern, file_name) is not None


LAWS: tuple[Law, ...] = (
    Law("1475", "İŞ KANUNU", date(1971, 8, 25), only_articles=("14",)),
    Law("4857", "İŞ KANUNU", date(2003, 5, 22), legacy_rules=True),
    Law(
        "5510",
        "SOSYAL SİGORTALAR VE GENEL SAĞLIK SİGORTASI KANUNU",
        date(2006, 5, 31),
        legacy_rules=True,
    ),
    Law("6356", "SENDİKALAR VE TOPLU İŞ SÖZLEŞMESİ KANUNU", date(2012, 10, 18)),
    Law("7036", "İŞ MAHKEMELERİ KANUNU", date(2017, 10, 12)),
    # Task 27b: one snapshot each; kabul tarihi from the header of the text ("Kabul Tarihi :").
    Law("506", "SOSYAL SİGORTALAR KANUNU", date(1964, 7, 17), status_from_file=True),
    Law("854", "DENİZ İŞ KANUNU", date(1967, 4, 20), status_from_file=True),
    Law(
        "2829",
        "SOSYAL GÜVENLİK KURUMLARINA TABİ OLARAK GEÇEN HİZMETLERİN BİRLEŞTİRİLMESİ HAKKINDA KANUN",
        date(1983, 5, 24),
        status_from_file=True,
    ),
    Law("3713", "TERÖRLE MÜCADELE KANUNU", date(1991, 4, 12), status_from_file=True),
    Law("4447", "İŞSİZLİK SİGORTASI KANUNU", date(1999, 8, 25), status_from_file=True),
    Law(
        "5953",
        "BASIN MESLEĞİNDE ÇALIŞANLARLA ÇALIŞTIRANLAR ARASINDAKİ MÜNASEBETLERİN TANZİMİ HAKKINDA "
        "KANUN",
        date(1952, 6, 13),
        status_from_file=True,
    ),
    Law("6098", "TÜRK BORÇLAR KANUNU", date(2011, 1, 11), status_from_file=True),
    Law("6331", "İŞ SAĞLIĞI VE GÜVENLİĞİ KANUNU", date(2012, 6, 20), status_from_file=True),
    Law("6735", "ULUSLARARASI İŞGÜCÜ KANUNU", date(2016, 7, 28), status_from_file=True),
)


def law_for_file(file_name: str) -> Law | None:
    return next((law for law in LAWS if law.matches(file_name)), None)


def law_by_number(number: str) -> Law | None:
    return next((law for law in LAWS if law.number == number), None)
