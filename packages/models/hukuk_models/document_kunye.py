"""The künye of a unit of a yönetmelik, tebliğ or genel yazı (task 27b), shared by the loader that
writes it (`hukuk_ingest.documents.citation`) and the agent that reads by it (task 27c): one
parser, not two.

- Key: stable and readable, ASCII, no spaces, so it fits a URL path segment. A yönetmelik or
  tebliğ: the kind and the file name ("yonetmelik-yillik-ucretli-izin-yonetmeligi"); a genel
  yazı: its date and the serial of its number: the last digit group that is not the letter's
  year ("E-58882920-045.99-106354419" -> "genel-yazi-2024-11-19-106354419"; "19662804-MEV-EC
  7103/2014" -> 7103, not 2014). Not the longest group: in the older form the longest is the
  unit code ("79961784/ 045/2717986"). The file name stands in when the letter does not show
  both.
- Unit: "m.4" (article; the second article numbered 4 of a text "m.4-2", `DUPLICATE_SEPARATOR`),
  "Geçici 1", the heading number ("1.1"), "b.3" (window), "Giriş" (text above the first article);
  a part of a long unit "m.4/2" (`PART_SEPARATOR`).
- Künye: "<key> <unit>"; the key never holds a space, so `parse_citation` splits at the first.
"""

import re
from datetime import date
from typing import Literal, NamedTuple

DocumentKind = Literal["yonetmelik", "teblig", "genel_yazi"]
DocumentCategory = Literal["regulation", "general_letter"]

KEY_PREFIX: dict[str, str] = {
    "yonetmelik": "yonetmelik",
    "teblig": "teblig",
    "genel_yazi": "genel-yazi",
}
# The knowledge base category of each kind (md. 28: a document type is its own list, task 27c).
KIND_CATEGORY: dict[str, DocumentCategory] = {
    "yonetmelik": "regulation",
    "teblig": "regulation",
    "genel_yazi": "general_letter",
}
MAX_KEY_CHARS = 80
# A part of a unit longer than the split limit: "m.4/2", "b.3/2".
PART_SEPARATOR = "/"
# A repeated article number: "m.4-2" (no space, so the unit stays one token of the künye).
DUPLICATE_SEPARATOR = "-"
_FOLD = str.maketrans(
    {
        "ç": "c",
        "ğ": "g",
        "ı": "i",
        "ö": "o",
        "ş": "s",
        "ü": "u",
        "â": "a",
        "î": "i",
        "û": "u",
        "Ç": "c",
        "Ğ": "g",
        "İ": "i",
        "I": "i",
        "Ö": "o",
        "Ş": "s",
        "Ü": "u",
        "Â": "a",
        "Î": "i",
        "Û": "u",
    }
)
_DIGITS_RE = re.compile(r"\d+")
_KEY_RE = re.compile(r"(?P<prefix>yonetmelik|teblig|genel-yazi)-[a-z0-9]+(?:-[a-z0-9]+)*")


def slug(text: str) -> str:
    """ASCII, lowercase, words joined by "-", at most `MAX_KEY_CHARS` (cut at a word end)."""
    folded = text.translate(_FOLD).lower()
    words = re.findall(r"[a-z0-9]+", folded)
    out = ""
    for w in words:
        nxt = f"{out}-{w}" if out else w
        if len(nxt) > MAX_KEY_CHARS:
            break
        out = nxt
    return out


def document_key(
    kind: str, file_stem: str, issued: date | None = None, number: str | None = None
) -> str:
    """The key of a document of `kind` (`KEY_PREFIX`); see the module docstring."""
    prefix = KEY_PREFIX[kind]
    if kind == "genel_yazi" and issued and number:
        groups = [g for g in _DIGITS_RE.findall(number) if int(g) != issued.year]
        if groups:
            return f"{prefix}-{issued.isoformat()}-{groups[-1]}"
    return f"{prefix}-{slug(file_stem)}"


def citation(key: str, unit: str) -> str:
    """ "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4"."""
    return f"{key} {unit}"


def parse_citation(text: str) -> tuple[str, str | None]:
    """(key, unit) of a künye; unit None for a bare key."""
    key, _, unit = text.strip().partition(" ")
    return key, (unit.strip() or None)


class DocumentKunye(NamedTuple):
    key: str
    # None: the künye names the whole document, which is read unit by unit.
    unit: str | None
    category: DocumentCategory


def document_kunye(text: str) -> DocumentKunye | None:
    """The key, unit and category of a document künye ("yonetmelik-... m.4", "genel-yazi-...
    b.1", or a bare key); None for any other text."""
    key, unit = parse_citation(text)
    found = _KEY_RE.fullmatch(key)
    if found is None:
        return None
    kind = "genel_yazi" if found["prefix"] == "genel-yazi" else found["prefix"]
    return DocumentKunye(key, unit, KIND_CATEGORY[kind])


def whole_unit(unit: str) -> str:
    """The unit a part belongs to: "m.4/2" -> "m.4", "b.3/2" -> "b.3"; a unit that is not a part
    as it is."""
    head, sep, tail = unit.rpartition(PART_SEPARATOR)
    return head if sep and head and tail.isdigit() else unit


def whole_citation(text: str) -> str | None:
    """The künye of the whole unit a document künye names: "<key> m.4/2" -> "<key> m.4" (one
    source however many parts it is read in, task 27c); None for a bare key or any other text."""
    found = document_kunye(text)
    if found is None or found.unit is None:
        return None
    return citation(found.key, whole_unit(found.unit))
