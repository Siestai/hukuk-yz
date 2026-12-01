"""`hukuk-ingest documents`: yönetmelik, tebliğ, genelge (iç emri, talimat) and genel yazı of the
Mevzuat folder -> documents.jsonl + coverage report (task 27b).

Input: the scan report of the Mevzuat folder (`hukuk-ingest scan`; paths relative to the Mevzuat
folder, with or without a leading "Mevzuat/"), its text cache, and the Mevzuat folder itself
(`--raw-dir`): a Word file is read again from it (the scan missed nested tables, O1). Optional
`--extra`: uploaded files as rows of the same shape with their `doc_type` (the kind) and either
`text` or a `text_ref` in the cache.

Per file, in this order, one outcome with a reason code (`coverage.jsonl`, `coverage.md`):
- `out_of_scope_folder`: Diğer mevzuat, Yargı Kararları, Görüş and anything not below; a path
  under a Görüş, Kitaplar or Denetmenlik folder is never read;
- `eskiler`: anything under an `Eskiler/` folder (older versions, never searched);
- Kanunlar: `statute` when a law of `statutes.laws.LAWS` (read by `hukuk-ingest statutes`),
  `amending_act` for an amending law ("... KANUNLARDA DEĞİŞİKLİK ..."), else `not_registered`;
- `form`: an annex form of a genelge ("EK.1", "EK.2 ..." in a "... ekleri" folder);
- `admin_acts`: a genelge `hukuk-ingest admin-acts` loads (2018/38, 2020/8): left as it is;
- `no_text`: the scan has no text for it; `empty`: fewer than `MIN_TEXT_CHARS` characters;
- `draft`: the head of the text says it is a draft (`header.is_draft`): not a norm;
- `fragment`: a yönetmelik or tebliğ whose article heads start at `FRAGMENT_FIRST_ARTICLE` or
  later, with no article before it: a piece of a document (the file starts at "MADDE 31");
- `duplicate`: the same text (whitespace aside) as a file kept earlier in path order (top
  folders first), or a genel yazı with the same date and number ("Sayı") as one kept earlier
  (the same letter, signed twice): the kept record lists it under `duplicates`;
- otherwise a record, read along the path `documents.split` chooses. On the articles path a text
  before the first article that is more than a heading block (longer than `HEAD_BLOCK_CHARS`,
  or a line longer than a heading) becomes the unit "Giriş" with the warning
  `text_before_first_article` (`medium`): an article whose head the splitter could not read is
  kept, not lost.

Yönetmelik and tebliğ become category `regulation`, genel yazı `general_letter` (record
`"record": "document"`, loaded by `app.loaders.documents`); genelge, iç emri and talimat stay
`admin_act` in the record shape of `hukuk-ingest admin-acts` (`"record": "admin_act"`), so their
künye stays "2020/20 m.2.3" ("2011/13 b.4" for a window).
"""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from hukuk_ingest.admin_acts import run as admin_acts
from hukuk_ingest.admin_acts.split import INTRO, Section, Split, split_act
from hukuk_ingest.clean import clean_text
from hukuk_ingest.detect import DetectedType
from hukuk_ingest.documents import citation, confidence
from hukuk_ingest.documents.header import Header, is_draft, read_header
from hukuk_ingest.documents.normalize import MAX_HEADING_CHARS, normalize
from hukuk_ingest.documents.split import (
    ARTICLES,
    HEADINGS,
    PATH_ORDER,
    WINDOWS,
    Tried,
    Unit,
    article_unit,
    looks_broken,
    part_name,
    split_parts,
    try_articles,
    try_headings,
    windows,
)
from hukuk_ingest.documents.status import HEAD_LINES, legal_status
from hukuk_ingest.extract import extract
from hukuk_ingest.statutes.laws import law_for_file

# Written into every record; the loader keys its idempotency on it. Bump it when a change here or
# in the modules of this package alters the units.
PARSER_VERSION = "1"
MIN_TEXT_CHARS = 200
# A yönetmelik or tebliğ whose first article head is this number or later is a fragment.
FRAGMENT_FIRST_ARTICLE = 5
# The head of a regulation above its first article: title, RG lines, part and section names and
# the first heading; 221 characters at most in the Mevzuat files of 2026-12-01 (none with a line
# over `MAX_HEADING_CHARS`). Longer, or with a longer line, it holds text of its own.
HEAD_BLOCK_CHARS = 400
FOLDER_KINDS = {
    "yonetmelik": "yonetmelik",
    "teblig": "teblig",
    "genel yazi": "genel_yazi",
    "genelge": "genelge",
}
STATUTE_FOLDER = "kanunlar"
NEVER_READ = frozenset({"gorus", "kitaplar", "denetmenlik"})
CATEGORIES = {
    "yonetmelik": "regulation",
    "teblig": "regulation",
    "genel_yazi": "general_letter",
    "genelge": "admin_act",
    "ic_emri": "admin_act",
    "talimat": "admin_act",
}
# `ingest_file.doc_type` of an upload -> kind.
DOC_TYPE_KINDS = {
    "yonetmelik": "yonetmelik",
    "teblig": "teblig",
    "genel_yazi": "genel_yazi",
    "genelge": "genelge",
    "ic_emri": "ic_emri",
}
EXCLUSIONS = (
    "out_of_scope_folder",
    "eskiler",
    "amending_act",
    "not_registered",
    "form",
    "admin_acts",
    "no_text",
    "empty",
    "draft",
    "fragment",
    "duplicate",
)
STATUTE = "statute"
_FILE_REF_RE = re.compile(r"^(\d{4})[_-]0*(\d+)(?!\d)")
_TEXT_REF_RE = re.compile(r"^(\d{4})/(\d+)$")
_FORM_RE = re.compile(r"^EK\b|^EK[.\s_-]*\d", re.IGNORECASE)
_AMENDING_RE = re.compile(r"KANUNLARDA\s+DE[ĞG]İŞİKLİK", re.IGNORECASE)
_FIRST_ARTICLE_RE = re.compile(r"^\s*(?:MADDE|Madde)\s+\d", re.MULTILINE)
_ARTICLE_NO_RE = re.compile(r"^\s*(?:MADDE|Madde)\s+(\d{1,3})(?!\d)", re.MULTILINE)
_SGK = "SOSYAL GÜVENLİK KURUMU"
_FOLD = str.maketrans({"ı": "i", "İ": "i", "I": "i"})


def fold(name: str) -> str:
    """Folder names compared without case and accents ("Genel Yazı" -> "genel yazi")."""
    plain = unicodedata.normalize("NFD", name.translate(_FOLD))
    return "".join(c for c in plain if not unicodedata.combining(c)).lower()


def relative(path: str) -> str:
    return path.removeprefix("Mevzuat/")


@dataclass
class Outcome:
    """One line of the coverage report."""

    path: str
    sha256: str
    folder: str
    kind: str | None = None
    category: str | None = None
    chosen: str | None = None  # articles | headings | windows | statute | None (excluded)
    excluded: str | None = None
    detail: str | None = None
    key: str | None = None
    units: int = 0
    bands: dict[str, int] = field(default_factory=dict)
    legal_status: str | None = None
    duplicate_of: str | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


# --- reading -------------------------------------------------------------------------------------


def _scan_warnings(row: dict[str, Any]) -> list[str]:
    """Document warnings from the scan: OCR text, and OCR text the scan judged borderline."""
    scan = set(row.get("warnings") or [])
    out = []
    if "ocr" in scan:
        out.append("ocr_text")
        if "borderline_quality" in scan:
            out.append("ocr_quality")
    elif "borderline_quality" in scan:
        out.append("text_quality_borderline")
    out += sorted(f"scan_{w}" for w in scan & {"weak_page_text", "empty_pages"})
    return out


def _text(
    row: dict[str, Any], text_cache: Path | None, raw_dir: Path | None
) -> tuple[str | None, list[str]]:
    """The text of a scan row (None: the scan has none), and warnings about how it was read. A
    Word file is read again from the raw file whenever the raw folder is given: the scan of
    2026-12-01 did not read nested tables (O1), and a cached text may be stale (one held the
    text of an older scan, the regulation three times)."""
    if "text" in row:
        return row["text"], []
    if row.get("status") != "ok" or not row.get("text_ref") or text_cache is None:
        return None, []
    text = (text_cache / row["text_ref"]).read_text(encoding="utf-8")
    raw = raw_dir / relative(row["path"]) if raw_dir else None
    if row.get("detected_type") == "docx" and raw is not None and raw.is_file():
        again = extract(raw, DetectedType.DOCX)
        if again.text and again.text.strip() and again.text.strip() != text.strip():
            return again.text, ["text_reextracted"]
    return text, []


def _text_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


# --- units ---------------------------------------------------------------------------------------


@dataclass
class Choice:
    path: str
    units: list[Unit]
    tried: list[Tried]
    split: Split | None  # the headings split (genelges: its sections carry amendment notes)
    warnings: list[str]  # document warnings of the path
    head: str  # the text before the first unit (for the legal status)


def _head_lines(text: str) -> str:
    return "\n".join([ln for ln in text.splitlines() if ln.strip()][:HEAD_LINES])


def choose(text: str, kind: str) -> Choice:
    """Read `text` along the first path of `PATH_ORDER[kind]` that holds."""
    tried: list[Tried] = []
    for path in PATH_ORDER[kind]:
        if path == ARTICLES:
            snap, changed, reason = try_articles(text)
            if snap is None:
                tried.append(Tried(path, reason or ""))
                continue
            units = [
                Unit(article_unit(a.article_no), k, a.heading, a.text, list(a.warnings))
                for k, a in enumerate(snap.articles)
            ]
            units[0].heading = first_heading(text)
            warnings = [w for w in snap.warnings if w.split(":", 1)[0] != "number_skipped"]
            if changed:
                warnings.append(f"layout_normalized:{changed}")
            first = snap.articles[0].article_no
            if first[:1].isdigit() and first.split()[0] != "1":
                warnings.append(f"starts_at_article:{first}")
            before = text_before_first_article(text)
            if holds_text(before):
                units.insert(0, Unit(INTRO, 0, "", before, ["text_before_first_article"]))
                for ordinal, u in enumerate(units):
                    u.ordinal = ordinal
            return Choice(path, units, tried, None, warnings, _head_lines(before or text))
        if path == HEADINGS:
            split, reason = try_headings(text)
            if split is None:
                tried.append(Tried(path, reason or ""))
                continue
            units = [
                Unit(s.section_no, s.ordinal, s.heading, s.text, list(s.warnings))
                for s in split.sections
            ]
            return Choice(path, units, tried, split, list(split.warnings), _head_lines(text))
    return Choice(WINDOWS, windows(text), tried, None, [], _head_lines(text))


def text_before_first_article(text: str) -> str:
    """The text above the first article head, read as the articles path reads it."""
    normalized, _ = normalize(clean_text(text))
    head = _FIRST_ARTICLE_RE.search(normalized)
    return normalized[: head.start()].strip() if head else ""


def holds_text(before: str) -> bool:
    """More than a heading block: longer than `HEAD_BLOCK_CHARS`, or a line longer than a
    heading."""
    lines = before.splitlines()
    return len(before) > HEAD_BLOCK_CHARS or any(
        len(ln.strip()) > MAX_HEADING_CHARS for ln in lines
    )


def is_fragment(text: str, kind: str) -> bool:
    """A yönetmelik or tebliğ whose article heads all stand at `FRAGMENT_FIRST_ARTICLE` or
    later."""
    if kind not in ("yonetmelik", "teblig"):
        return False
    normalized, _ = normalize(clean_text(text))
    numbers = [int(m.group(1)) for m in _ARTICLE_NO_RE.finditer(normalized)]
    return bool(numbers) and min(numbers) >= FRAGMENT_FIRST_ARTICLE


def exclusion(text: str, kind: str) -> str | None:
    """The reason a text that is long enough is still not loaded: `draft` or `fragment`."""
    if is_draft(text):
        return "draft"
    if is_fragment(text, kind):
        return "fragment"
    return None


def letter_identity(text: str, file_name: str) -> tuple[str, str] | None:
    """(date, number) of a genel yazı that shows both: the letter itself, whatever its file."""
    header = read_header(text, "genel_yazi", file_name)
    if header.issued is None or header.number is None:
        return None
    return header.issued.isoformat(), header.number


def first_heading(text: str) -> str:
    """The heading of the first article: the line just above its head when it reads like one
    (short, not in capitals, not closing a sentence). The statute splitter takes every line
    above the first head, so the document title would become part of it."""
    normalized, _ = normalize(clean_text(text))
    head = _FIRST_ARTICLE_RE.search(normalized)
    lines = [ln.strip() for ln in normalized[: head.start() if head else 0].splitlines()]
    above = next((ln for ln in reversed(lines) if ln), "")
    if not above or len(above) > MAX_HEADING_CHARS or above == above.upper() or above[-1] in ".;:":
        return ""
    return above


def _unit_warnings(unit: Unit, document: list[str]) -> list[str]:
    """The unit's own warnings, the document's that bear on every unit, and `broken_text`."""
    warnings = [*unit.warnings, *document]
    if looks_broken(unit.text):
        warnings.append("broken_text")
    return sorted(set(warnings))


def _parts(units: list[Unit]) -> list[Unit]:
    """Units with every long one cut into parts."""
    out: list[Unit] = []
    for u in units:
        pieces = split_parts(u.text)
        if len(pieces) == 1:
            out.append(u)
            continue
        for k, (text, forced) in enumerate(pieces, 1):
            name = part_name(u.unit, k)
            extra = [f"part:{k}/{len(pieces)}", *(["cut_inside_paragraph"] if forced else [])]
            out.append(Unit(name, 0, u.heading, text, [*u.warnings, *extra]))
    for ordinal, u in enumerate(out):
        u.ordinal = ordinal
    return out


# --- documents (regulation, general letter) ------------------------------------------------------

# Document warnings that bear on every unit (the band rules read them on the unit).
_EVERY_UNIT = ("ocr_text", "ocr_quality", "ref_mismatch")


def _per_unit(document: list[str]) -> list[str]:
    return [w for w in document if w.split(":", 1)[0] in _EVERY_UNIT]


def document_record(
    row: dict[str, Any], text: str, kind: str, header: Header, key: str, warnings: list[str]
) -> dict[str, Any]:
    """The record of a yönetmelik, tebliğ or genel yazı."""
    choice = choose(text, kind)
    units = _parts(choice.units)
    doc_warnings = sorted({*warnings, *header.warnings, *choice.warnings})
    if header.text_kind and header.text_kind != kind:
        doc_warnings.append(f"kind_mismatch:{header.text_kind}")
    status, evidence = legal_status(PurePosixPath(row["path"]).name, choice.head)
    issued = header.rg_date if kind in ("yonetmelik", "teblig") else header.issued
    name = header.title or PurePosixPath(row["path"]).stem
    unit_rows = []
    for u in units:
        unit_warnings = _unit_warnings(u, _per_unit(doc_warnings))
        unit_rows.append(
            {
                "unit": u.unit,
                "ordinal": u.ordinal,
                "heading": u.heading,
                "text": u.text,
                "warnings": unit_warnings,
                "confidence": confidence.band(unit_warnings),
            }
        )
    return {
        "record": "document",
        "key": key,
        "parser_version": PARSER_VERSION,
        "category": CATEGORIES[kind],
        "kind": kind,
        "title": header.title,
        "name": name,
        "label": citation.document_label(
            kind, name, issuer=header.issuer, issued=issued, number=header.number
        ),
        "issuer": header.issuer,
        "rg_date": header.rg_date.isoformat() if header.rg_date else None,
        "rg_no": header.rg_no,
        "number": header.number,
        "subject": header.subject,
        "date": issued.isoformat() if issued else None,
        "legal_status": status,
        "legal_status_evidence": evidence,
        "path": choice.path,
        "tried": [t.__dict__ for t in choice.tried],
        "status": row.get("status", "ok"),
        "file": _file(row),
        "duplicates": [],
        "warnings": sorted(set(doc_warnings)),
        "units": unit_rows,
    }


def _file(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": row["path"],
        "sha256": row["sha256"],
        "size": row.get("size", 0),
        "detected_type": row.get("detected_type"),
    }


# --- genelges (admin_act) ------------------------------------------------------------------------


def genelge_ref(file_name: str, masthead: Split) -> tuple[str | None, list[str]]:
    """The genelge number: the file name's ("2020-39 ..."), else the one the text states. When
    both exist and differ the file name's is kept with a warning (an OCR text read "1021/36"
    for the file "2021-38 ...")."""
    from_name = f"{m.group(1)}/{m.group(2)}" if (m := _FILE_REF_RE.match(file_name)) else None
    from_text = masthead.ref if masthead.ref and _TEXT_REF_RE.match(masthead.ref) else None
    if from_name and from_text and from_name != from_text:
        return from_name, [f"ref_mismatch:{from_text}"]
    return from_name or from_text, []


def _sections(choice: Choice, masthead: Split) -> list[Section]:
    """The units of a genelge as `admin_acts.split.Section`s (the headings path keeps its own)."""
    if choice.split is not None:
        return choice.split.sections
    return [
        Section(u.unit, u.ordinal, u.heading, u.text.split("\n"), [0, 0], [], list(u.warnings))
        for u in choice.units
    ]


def _cut_section(
    record: dict[str, Any], names: list[str], texts: list[str]
) -> list[dict[str, Any]]:
    """A section record cut into its parts: the same versions with the text of each part."""
    out = []
    for k, (name, text) in enumerate(zip(names, texts, strict=True), 1):
        part = json.loads(json.dumps(record))
        part["section_no"] = name
        part["versions"] = [{**v, "text": text} for v in record["versions"]]
        part["warnings"] = sorted({*record["warnings"], f"part:{k}/{len(names)}"})
        if k > 1:
            part["children"] = []
        out.append(part)
    return out


def genelge_record(
    row: dict[str, Any], text: str, kind: str, ref: str, warnings: list[str], title: str | None
) -> dict[str, Any]:
    """The record of a genelge, iç emri or talimat, in the shape of `hukuk-ingest admin-acts`."""
    masthead = split_act(text)
    choice = choose(text, kind)
    sections = _sections(choice, masthead)
    ancestors = admin_acts.ancestors_of(sections)
    latest = admin_acts.latest_snapshot(masthead, sections)
    ocr = "ocr_text" in warnings
    records = [
        admin_acts.section_record(s, ancestors[s.section_no], masthead, latest, ocr)
        for s in sections
    ]
    # cut long sections; the children lists name the parts of a cut child
    out: list[dict[str, Any]] = []
    renamed: dict[str, list[str]] = {}
    for rec in records:
        text_of = rec["versions"][0]["text"]
        pieces = split_parts(text_of)
        if len(pieces) == 1:
            out.append(rec)
            continue
        names = [part_name(rec["section_no"], k) for k in range(1, len(pieces) + 1)]
        renamed[rec["section_no"]] = names
        parts = _cut_section(rec, names, [p for p, _ in pieces])
        for part, (_, forced) in zip(parts, pieces, strict=True):
            if forced:
                part["warnings"] = sorted({*part["warnings"], "cut_inside_paragraph"})
        out += parts
    doc_warnings = sorted({*warnings, *choice.warnings})
    for ordinal, rec in enumerate(out):
        rec["ordinal"] = ordinal
        rec["children"] = [n for c in rec["children"] for n in renamed.get(c, [c])]
        unit_warnings = set(rec["warnings"]) - {"issue_date_unknown"}
        unit_warnings |= set(_per_unit(doc_warnings))
        if choice.path == WINDOWS:
            unit_warnings.add("window")
        if looks_broken(rec["versions"][0]["text"]):
            unit_warnings.add("broken_text")
        if masthead.issue_date is None:
            unit_warnings.add("date_unknown")
        rec["warnings"] = sorted(unit_warnings)
        rec["confidence"] = confidence.band(rec["warnings"])
    status, evidence = legal_status(PurePosixPath(row["path"]).name, choice.head)
    issuer = "sgk" if _SGK in text[:5000] else "other"
    return {
        "record": "admin_act",
        "ref": ref,
        "parser_version": PARSER_VERSION,
        "category": CATEGORIES[kind],
        "status": row.get("status", "ok"),
        "file": _file(row),
        "issuer": issuer,
        "kind": kind,
        "title": title,
        "subject": " ".join(masthead.subject.split()) if masthead.subject else None,
        "date": masthead.issue_date.isoformat() if masthead.issue_date else None,
        "latest_snapshot_date": latest,
        "incorporated": masthead.incorporated,
        "legal_status": status,
        "legal_status_evidence": evidence,
        "path": choice.path,
        "tried": [t.__dict__ for t in choice.tried],
        "duplicates": [],
        "warnings": doc_warnings,
        "sections": out,
    }


def _genelge_kind(file_name: str) -> str:
    folded = fold(file_name)
    if "ic emri" in folded:
        return "ic_emri"
    if "talimat" in folded:
        return "talimat"
    return "genelge"


def _upper_title(text: str) -> str | None:
    """The opening lines in capitals ("SOSYAL GÜVENLİK DENETMENLERİ" / "ÇALIŞMA TALİMATI"): the
    title of a document without a number."""
    lines = []
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()][:4]:
        if line != line.upper() or not any(c.isalpha() for c in line) or line == "İÇİNDEKİLER":
            break
        lines.append(line)
    return " ".join(lines) or None


# --- one document ---------------------------------------------------------------------------------


def build(
    row: dict[str, Any], text: str, kind: str, keys: set[str], warnings: list[str] | None = None
) -> dict[str, Any]:
    """The record of one document of `kind` whose text is `text`; `keys` holds the keys given so
    far (a new one is added). Pure: also used for uploads (`app.loaders.documents`)."""
    warnings = [*(warnings or []), *_scan_warnings(row)]
    name = PurePosixPath(row["path"]).name
    if CATEGORIES[kind] == "admin_act":
        ref, ref_warnings = genelge_ref(name, split_act(text))
        title = _upper_title(text)
        if ref is None:
            stem = citation.slug(PurePosixPath(name).stem)
            ref = _unique(f"{kind.replace('_', '-')}-{stem}", row, keys)
        keys.add(ref)
        return genelge_record(row, text, kind, ref, [*warnings, *ref_warnings], title)
    header = read_header(text, kind, name)
    issued = header.rg_date if kind in ("yonetmelik", "teblig") else header.issued
    key = _unique(
        citation.document_key(kind, PurePosixPath(name).stem, issued, header.number), row, keys
    )
    keys.add(key)
    return document_record(row, text, kind, header, key, warnings)


def _unique(key: str, row: dict[str, Any], keys: set[str]) -> str:
    return key if key not in keys else f"{key}-{row['sha256'][:8]}"


# --- the folder ----------------------------------------------------------------------------------


def _sort_key(row: dict[str, Any]) -> tuple[int, str]:
    """Top folders first, then path order: the copy that is kept of a duplicate."""
    return (relative(row["path"]).count("/"), relative(row["path"]))


def _classify(row: dict[str, Any]) -> Outcome | tuple[Outcome, str]:
    """The outcome of a row that is excluded or a statute, or (outcome, kind) to read it."""
    rel = relative(row["path"])
    parts = PurePosixPath(rel).parts
    folders = [fold(p) for p in parts[:-1]]
    out = Outcome(row["path"], row["sha256"], parts[0] if len(parts) > 1 else "")
    top = folders[0] if folders else ""
    if NEVER_READ & set(folders) or (top not in FOLDER_KINDS and top != STATUTE_FOLDER):
        out.excluded = "out_of_scope_folder"
        return out
    if "eskiler" in folders:
        out.excluded = "eskiler"
        return out
    name = parts[-1]
    if top == STATUTE_FOLDER:
        out.kind = "kanun"
        if _AMENDING_RE.search(name):
            out.excluded = "amending_act"
        elif (law := law_for_file(name)) is not None:
            out.chosen, out.category, out.key = STATUTE, "statute", law.number
        else:
            out.excluded = "not_registered"
        return out
    kind = FOLDER_KINDS[top]
    if kind == "genelge":
        kind = _genelge_kind(name)
        if any("ekleri" in f for f in folders) and _FORM_RE.match(name):
            out.excluded = "form"
            return out
        if (m := _FILE_REF_RE.match(name)) and f"{m.group(1)}/{m.group(2)}" in admin_acts.IN_SCOPE:
            out.excluded, out.key = "admin_acts", f"{m.group(1)}/{m.group(2)}"
            return out
    out.kind, out.category = kind, CATEGORIES[kind]
    return out, kind


def _summarize(out: Outcome, record: dict[str, Any]) -> None:
    units = record["units"] if record["record"] == "document" else record["sections"]
    out.chosen = record["path"]
    out.key = record.get("key") or record.get("ref")
    out.units = len(units)
    out.bands = dict(Counter(u["confidence"] for u in units))
    out.legal_status = record["legal_status"]
    out.warnings = record["warnings"]


def run_rows(
    rows: list[dict[str, Any]],
    text_cache: Path | None,
    raw_dir: Path | None,
    extra: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[Outcome]]:
    """Records and coverage lines of the scan rows (and of the uploads in `extra`)."""
    records: list[dict[str, Any]] = []
    outcomes: list[Outcome] = []
    kept: dict[str, tuple[str, dict[str, Any]]] = {}  # text hash -> (path, record)
    letters: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}  # (date, number) -> same
    keys: set[str] = set()
    todo: list[tuple[dict[str, Any], Outcome, str]] = []
    for row in sorted(rows, key=_sort_key):
        found = _classify(row)
        if isinstance(found, Outcome):
            outcomes.append(found)
        else:
            todo.append((row, *found))
    for row in extra or []:
        kind = DOC_TYPE_KINDS.get(row.get("doc_type") or "")
        out = Outcome(row["path"], row["sha256"], "upload", kind, CATEGORIES.get(kind or ""))
        if kind is None:
            out.excluded, out.detail = "out_of_scope_folder", f"doc_type {row.get('doc_type')}"
            outcomes.append(out)
        else:
            todo.append((row, out, kind))
    for row, out, kind in todo:
        text, read_warnings = _text(row, text_cache, raw_dir)
        if text is None:
            out.excluded, out.detail = "no_text", f"scan {row.get('status')} {row.get('reason')}"
        elif len(text.strip()) < MIN_TEXT_CHARS:
            out.excluded, out.detail = "empty", f"{len(text.strip())} chars"
        elif reason := exclusion(text, kind):
            out.excluded = reason
        else:
            digest = _text_hash(text)
            letter = letter_identity(text, row["path"]) if kind == "genel_yazi" else None
            same = kept.get(digest) or (letters.get(letter) if letter else None)
            if same is not None:
                out.excluded, out.duplicate_of = "duplicate", same[0]
                same[1]["duplicates"].append(row["path"])
            else:
                record = build(row, text, kind, keys, read_warnings)
                kept[digest] = (row["path"], record)
                if letter is not None:
                    letters[letter] = (row["path"], record)
                records.append(record)
                _summarize(out, record)
        outcomes.append(out)
    return records, outcomes


def read_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def coverage_markdown(outcomes: list[Outcome]) -> str:
    """The summary the manager checks before a load: by folder and path, exclusions by reason,
    units and bands; then one line per file."""
    by_folder: dict[str, Counter[str]] = defaultdict(Counter)
    units: Counter[str] = Counter()
    bands: Counter[tuple[str, str]] = Counter()
    for o in outcomes:
        by_folder[o.folder][o.chosen or f"excluded:{o.excluded}"] += 1
        if o.chosen and o.chosen != STATUTE:
            units[o.category or ""] += o.units
            for band, n in o.bands.items():
                bands[(o.category or "", band)] += n
    columns = sorted({c for counts in by_folder.values() for c in counts})
    lines = ["# Documents coverage", "", f"Files: {len(outcomes)}", ""]
    lines += ["| folder | " + " | ".join(columns) + " | total |"]
    lines += ["|---" * (len(columns) + 2) + "|"]
    for folder, counts in sorted(by_folder.items()):
        cells = " | ".join(str(counts.get(c, 0)) for c in columns)
        lines.append(f"| {folder or '(root)'} | {cells} | {sum(counts.values())} |")
    reasons = Counter(o.excluded for o in outcomes if o.excluded)
    lines += ["", "## Excluded by reason", ""]
    lines += [f"- {reason}: {n}" for reason, n in sorted(reasons.items())]
    lines += ["", "## Units and bands by category", ""]
    for category, n in sorted(units.items()):
        split = ", ".join(f"{b} {bands[(category, b)]}" for b in ("high", "medium", "low"))
        lines.append(f"- {category}: {n} units ({split})")
    lines += ["", "## Files", ""]
    lines += ["| path | kind | path chosen | key | units | bands | status | excluded |"]
    lines += ["|---|---|---|---|---|---|---|---|"]
    for o in sorted(outcomes, key=lambda o: o.path):
        why = o.excluded or ""
        if o.duplicate_of:
            why += f" (of {o.duplicate_of})"
        elif o.detail:
            why += f" ({o.detail})"
        band_text = " ".join(f"{b}:{o.bands[b]}" for b in ("high", "medium", "low") if b in o.bands)
        lines.append(
            f"| {o.path} | {o.kind or ''} | {o.chosen or ''} | {o.key or ''} | {o.units or ''} "
            f"| {band_text} | {o.legal_status or ''} | {why} |"
        )
    return "\n".join(lines) + "\n"


def run(
    scan_report: Path,
    text_cache: Path,
    raw_dir: Path | None,
    out: Path,
    extra: Path | None = None,
) -> tuple[list[dict[str, Any]], list[Outcome]]:
    records, outcomes = run_rows(
        read_rows(scan_report), text_cache, raw_dir, read_rows(extra) if extra else None
    )
    out.mkdir(parents=True, exist_ok=True)
    with (out / "documents.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (out / "coverage.jsonl").open("w", encoding="utf-8") as fh:
        for o in outcomes:
            fh.write(json.dumps(o.to_dict(), ensure_ascii=False) + "\n")
    (out / "coverage.md").write_text(coverage_markdown(outcomes), encoding="utf-8")
    return records, outcomes
