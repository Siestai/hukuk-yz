"""What the head of a document says about it (task 27b): title as written, issuer, Resmî Gazete
date and number, and for a genel yazı its number ("Sayı"), date and subject ("Konu").

The text comes first: the RG lines of a yönetmelik or tebliğ ("Resmi Gazete Tarihi: 26.05.2011
Resmi Gazete Sayısı: 27945", "Yayımlandığı Resmî Gazetenin Tarihi : 4/6/2022 Sayısı : 31856",
"13 Nisan 2016 ÇARŞAMBA Resmi Gazete Sayı : 29683"), the "Sayı / Konu" lines of a letter (the
rules of `classify`, task 13a). The file name is read only for an RG date it marks as one
("... Tebliğ_R G _1 Nisan 2015 ÇARŞAMBA.docx"); a date in a file name without "RG" may be the
date of a later version ("... SON HALİ 23 12 2013") and is not taken. A field not found stays
None: nothing is invented (md. 25).
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from hukuk_ingest.classify import rules
from hukuk_ingest.quality import PAGE_BREAK

MONTHS = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()
_MONTH = r"(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)"
_NUM_DATE = r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})"
_NAME_DATE = rf"(\d{{1,2}})\s+{_MONTH}\s+(\d{{4}})"
_RG_RE = re.compile(r"Resm[iî]\s*Gazete", re.IGNORECASE)
_RG_NO_RE = re.compile(r"(?:Sayısı|Sayı|No)\s*[.:]?\s*(\d{4,6})")
_NUM_DATE_RE = re.compile(rf"(?<!\d){_NUM_DATE}(?!\d)")
_NAME_DATE_RE = re.compile(_NAME_DATE, re.IGNORECASE)
_FILE_RG_RE = re.compile(
    rf"(?:(?<![^\W\d_])R\s*\.?\s*G(?![^\W\d_])|Resm[iî]\s*Gazete)[\s_.-]*"
    rf"(?:{_NUM_DATE}|{_NAME_DATE})",
    re.IGNORECASE,
)
_KIND_WORD_RE = re.compile(r"YÖNETMELİ[ĞK]|TEBLİĞ", re.IGNORECASE)
_SERIES_RE = re.compile(r"^\s*\((?:SIRA|Sıra|SERİ|Seri)?\s*(?:NO|No)\s*[:\-]?\s*\d+\)")
_ISSUER_LINE_RE = re.compile(r"(?:ndan|nden)[:;]\s*$")
_STRUCTURE_RE = re.compile(
    r"^\s*(?:MADDE|Madde|BİRİNCİ|BIRINCI|İKİNCİ|Amaç|AMAÇ|Kapsam|[IVX]+\s*[-–.]|\d+\s*[-–.)])"
)
_SKIP_LINE_RE = re.compile(
    r"^\s*(?:Sayfa\s+\d|Başbakanlık\s+Mevzuat|\d+\s*$|T\.\s*C\.?\s*$|TEBLİĞ\s*$|YÖNETMELİK\s*$)"
    r"|Resm[iî]\s*Gazete|Kararının\s+Tarihi",
    re.IGNORECASE,
)
_FOOTNOTE_MARK_RE = re.compile(r"\s*\(\d{1,2}\)\s*$")
_FIRST_ARTICLE_RE = re.compile(r"^\s*(?:MADDE|Madde)\s*1\b", re.MULTILINE)
_INSTITUTION_RE = re.compile(r"KURUMU|BAKANLI[ĞG]I|BAŞKANLI[ĞG]I|MÜDÜRLÜ[ĞG]Ü")
_DRAFT_WORD_RE = re.compile(r"(?<![^\W\d_])TASLA(?:K|ĞI)(?![^\W\d_])")
_DRAFT_LINE_RE = re.compile(r"^\W*(?:TASLAK|Taslak)\W*$")
_TITLE_LINES = 4
_HEAD_LINES = 14


@dataclass
class Header:
    title: str | None = None  # as written in the text
    issuer: str | None = None
    rg_date: date | None = None
    rg_no: str | None = None
    number: str | None = None  # "Sayı" of a letter or genelge
    issued: date | None = None  # the date of a letter or genelge
    subject: str | None = None  # "Konu"
    text_kind: str | None = None  # the kind the text names, for the cross-check with the folder
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        for k in ("rg_date", "issued"):
            out[k] = out[k].isoformat() if out[k] else None
        out.pop("warnings")
        return out


def _day(d: str, m: str, y: str) -> date | None:
    try:
        month = int(m) if m.isdigit() else MONTHS.index(m.replace("I", "ı").lower()) + 1
        return date(int(y), month, int(d))
    except ValueError:
        return None


def _first_date(text: str) -> date | None:
    found = [
        (m.start(), _day(*m.groups()))
        for regex in (_NUM_DATE_RE, _NAME_DATE_RE)
        for m in regex.finditer(text)
    ]
    found = [(at, d) for at, d in found if d]
    return min(found)[1] if found else None


def read_rg(head: str) -> tuple[date | None, str | None]:
    """RG date and number from the lines that name the Resmî Gazete (and the 3 lines after one,
    where a value may stand on its own line)."""
    lines = [ln for ln in head.splitlines() if ln.strip()]
    rg_date = rg_no = None
    for k, line in enumerate(lines):
        if not _RG_RE.search(line):
            continue
        window = " ".join(lines[k : k + 4])
        at = _RG_RE.search(window)
        assert at is not None
        if rg_no is None and (m := _RG_NO_RE.search(window, at.end())):
            rg_no = m.group(1)
        if rg_date is None:
            # the date stands before "Resmi Gazete" on a mevzuat print header, else after it
            rg_date = _first_date(window[at.end() :]) or _first_date(line[: at.start()])
    return rg_date, rg_no


def rg_from_file_name(file_name: str) -> date | None:
    m = _FILE_RG_RE.search(file_name)
    if not m:
        return None
    g = m.groups()
    return _day(*g[:3]) if g[0] else _day(*g[3:])


def read_title(head: str) -> tuple[str | None, str | None]:
    """(title as written, issuer) of a yönetmelik or tebliğ: the lines up to the one with the
    kind word (and a series number on the line after it), after the page and RG lines and the
    issuer line ("... Bakanlığından:")."""
    issuer = None
    title: list[str] = []
    lines = [ln.strip() for ln in head.splitlines() if ln.strip()][:_HEAD_LINES]
    for k, line in enumerate(lines):
        if not title and _ISSUER_LINE_RE.search(line):
            issuer = line.rstrip(":;").strip()
            continue
        if not title and _SKIP_LINE_RE.search(line):
            continue
        if _STRUCTURE_RE.match(line) or len(title) == _TITLE_LINES:
            break
        title.append(line.lstrip("-–— ").strip())
        if _KIND_WORD_RE.search(line):
            if k + 1 < len(lines) and _SERIES_RE.match(lines[k + 1]):
                title.append(lines[k + 1])
            return _FOOTNOTE_MARK_RE.sub("", " ".join(title)).strip(), issuer
    return None, issuer


def institution(head: str) -> str | None:
    """The first line of the first page in capitals that names an institution ("SOSYAL GÜVENLİK
    KURUMU BAŞKANLIĞI"): the letterhead of a letter or a genelge, which the PDF text may put at
    the top or at the bottom of the page."""
    first_page = head.split(PAGE_BREAK, 1)[0]
    for line in [ln.strip() for ln in first_page.splitlines() if ln.strip()]:
        if line == line.upper() and _INSTITUTION_RE.search(line) and len(line) <= 120:
            return line
    return None


def is_draft(text: str) -> bool:
    """The head of the text says it is a draft: a line in capitals of the head with the word
    "TASLAK" / "TASLAĞI" ("... HAKKINDA TEBLİĞ TASLAĞI"), or a line that is the word alone. A
    letter whose subject names a draft ("Konu: Yönetmelik taslağı hakkında") is no draft."""
    head = text[:3000]
    if first := _FIRST_ARTICLE_RE.search(head):
        head = head[: first.start()]
    for line in [ln.strip() for ln in head.splitlines() if ln.strip()][:_HEAD_LINES]:
        if _DRAFT_LINE_RE.match(line) or (line == line.upper() and _DRAFT_WORD_RE.search(line)):
            return True
    return False


def read_header(text: str, kind: str, file_name: str) -> Header:
    """The header of a document of `kind` (yonetmelik, teblig, genel_yazi, genelge, ic_emri,
    talimat); `text` is its extracted text, `file_name` the name of its file."""
    head = text[:3000]
    if first := _FIRST_ARTICLE_RE.search(head):  # the RG lines of a regulation stand above it
        head = head[: first.start()]
    out = Header()
    if kind in ("yonetmelik", "teblig"):
        out.title, out.issuer = read_title(head)
        out.rg_date, out.rg_no = read_rg(head)
        if out.rg_date is None and (from_name := rg_from_file_name(file_name)):
            out.rg_date = from_name
            out.warnings.append("rg_date_from_file_name")
        found = rules.regulation(text)
        if "doc_type" in found:
            out.text_kind = found["doc_type"].value
    elif kind == "genel_yazi":
        found = rules.genel_yazi(text)
        out.text_kind = "genel_yazi" if found else None
        if rules.genelge(text):
            out.text_kind = "genelge"
        out.number = found["official_ref"].value if "official_ref" in found else None
        out.subject = found["title"].value if "title" in found else None
        out.issuer = institution(text)
        if "doc_date" in found:
            out.issued = date.fromisoformat(found["doc_date"].value)
    else:
        found = rules.genelge(text)
        out.text_kind = "genelge" if found else None
        out.issuer = institution(text)
        out.subject = found["title"].value if "title" in found else None
    return out
