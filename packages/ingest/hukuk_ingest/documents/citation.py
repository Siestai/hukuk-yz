"""How a yönetmelik, tebliğ or genel yazı and its units are named (task 27b): the document key, the
künye the agent reads a unit by, and the label a person reads. Genelges, iç emirleri and
talimatlar keep the künye of `admin_acts.citation` ("2020/20 m.2.3", "2011/13 b.4").

- Key: stable and readable, ASCII, no spaces, so it fits a URL path segment. A yönetmelik or
  tebliğ: the kind and the file name ("yonetmelik-yillik-ucretli-izin-yonetmeligi"): the file
  name does not change when the parser does, the title read from the text may. A genel yazı:
  its date and the serial of its number: the last digit group that is not the letter's year
  ("E-58882920-045.99-106354419" -> "genel-yazi-2024-11-19-106354419"; "19662804-MEV-EC
  7103/2014" -> 7103, not 2014). Not the longest group: in the older form the longest is the
  unit code ("79961784/ 045/2717986"). The file name stands in when the letter does not show
  both. Two documents with the same key: the later one (in
  path order) gets the first 8 characters of its sha256 appended.
- Unit: "m.4" (article), "Geçici 1", the heading number ("1.1"), "b.3" (window); a part of a
  long unit "m.4/2" (`split.PART_SEPARATOR`).
- Künye: "<key> <unit>"; the key never holds a space, so `parse_citation` splits at the first.
- Label: "Yıllık Ücretli İzin Yönetmeliği m.4", "SGK genel yazısı 19.11.2024 tarih ve
  E-58882920-045.99-106354419 sayılı, b.1".
"""

import re
from datetime import date

KEY_PREFIX = {"yonetmelik": "yonetmelik", "teblig": "teblig", "genel_yazi": "genel-yazi"}
MAX_KEY_CHARS = 80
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
_SMALL_WORDS = frozenset("ve veya ile ya da de ki için dair ilişkin hakkında".split())
_SGK = "SOSYAL GÜVENLİK KURUMU"
_DIGITS_RE = re.compile(r"\d+")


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


def _tr_title_word(word: str, first: bool) -> str:
    lower = word.replace("İ", "i").replace("I", "ı").lower()
    if not first and lower in _SMALL_WORDS:
        return lower
    head = lower[:1]
    head = {"i": "İ", "ı": "I"}.get(head, head.upper())
    return head + lower[1:]


def display_title(title: str) -> str:
    """A title printed in capitals ("YILLIK ÜCRETLİ İZİN YÖNETMELİĞİ") in title case, the Turkish
    way ("Yıllık Ücretli İzin Yönetmeliği"); any other title as it is."""
    if title != title.upper():
        return title
    words = title.split()
    return " ".join(_tr_title_word(w, k == 0) for k, w in enumerate(words))


def issuer_short(issuer: str | None) -> str | None:
    """ "SGK" for the Sosyal Güvenlik Kurumu; None for any other or unknown issuer."""
    if issuer and _SGK in issuer.replace("i", "İ").upper():
        return "SGK"
    return None


def document_label(
    kind: str,
    name: str,
    *,
    issuer: str | None = None,
    issued: date | None = None,
    number: str | None = None,
) -> str:
    """The document as a person reads it: "Yıllık Ücretli İzin Yönetmeliği", "SGK genel yazısı
    19.11.2024 tarih ve E-... sayılı"."""
    if kind != "genel_yazi":
        return display_title(name)
    who = issuer_short(issuer)
    head = f"{who} genel yazısı" if who else "Genel yazı"
    if issued and number:
        return f"{head} {issued.strftime('%d.%m.%Y')} tarih ve {number} sayılı"
    if issued:
        return f"{head} {issued.strftime('%d.%m.%Y')} tarihli"
    return f"{head} ({name})"


def unit_label(document: str, kind: str, unit: str) -> str:
    """ "Yıllık Ücretli İzin Yönetmeliği m.4"; "SGK genel yazısı ... sayılı, b.1"."""
    return f"{document}, {unit}" if kind == "genel_yazi" else f"{document} {unit}"
