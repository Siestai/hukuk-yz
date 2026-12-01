"""How a genelge (or an SGK iç emri or talimat) and its sections are named in titles, headers and
citations."""

import re

from hukuk_ingest.admin_acts.split import INTRO

ISSUER_LABELS = {"sgk": "SGK"}
# The word after the issuer: "SGK Genelgesi 2020/8", "SGK İç Emri 2014/4".
KIND_WORDS = {"genelge": "Genelgesi", "ic_emri": "İç Emri", "talimat": "Talimatı"}
_PLAIN_WORDS = {"genelge": "Genelge", "ic_emri": "İç Emri", "talimat": "Talimat"}
_NUMBER_RE = re.compile(r"^\d{4}/\d+$")
# Window units of a genelge without numbered headings ("b.4", task 27b) and articles that are not
# numbered ("Geçici 1") stand as they are.
_AS_IS = ("b.", "Geçici ", "Ek ")


def act_label(ref: str, issuer: str | None, kind: str = "genelge", title: str | None = None) -> str:
    """ "SGK Genelgesi 2020/8"; "Genelge 2020/8" for an issuer without a short name. A document
    without a year/number ref (a talimat: its ref is a key) is named by its `title`."""
    if not _NUMBER_RE.match(ref) and title:
        return title
    label = ISSUER_LABELS.get(issuer or "")
    if label:
        return f"{label} {KIND_WORDS.get(kind, KIND_WORDS['genelge'])} {ref}"
    return f"{_PLAIN_WORDS.get(kind, _PLAIN_WORDS['genelge'])} {ref}"


def section_label(section_no: str) -> str:
    """ "m.2.6.2.5"; the opening text ("Giriş"), a window ("b.4") and an unnumbered article
    ("Geçici 1") stand as they are."""
    if section_no == INTRO or section_no.startswith(_AS_IS):
        return section_no
    return f"m.{section_no}"


def citation(ref: str, section_no: str) -> str:
    """ "2020/8 m.2.6.2.5", "2011/13 b.4": the künye the agent reads a section by."""
    return f"{ref} {section_label(section_no)}"
