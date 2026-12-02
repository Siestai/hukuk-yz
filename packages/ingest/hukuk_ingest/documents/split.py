"""The units of a document and the path that found them (task 27b).

Every document is read along one of three paths, chosen per document and recorded:

* `articles`: "MADDE 1 – ..." articles (`statutes.split.split_statute` on the text with the
  article-head layout normalised, `documents.normalize`);
* `headings`: numbered headings "2.6.2.5- ..." (`admin_acts.split.split_act`);
* `windows`: no structure the splitters can trust: windows of the text cut at paragraph ends,
  about `WINDOW_MIN_CHARS`..`WINDOW_MAX_CHARS` long, numbered `b.1`, `b.2`, ...

A path is taken when its result passes the checks below (`try_articles`, `try_headings`); the
order depends on the kind (`PATH_ORDER`), and windows always succeed. Any unit longer than
`MAX_UNIT_CHARS` is then cut into parts at paragraph ends (`split_parts`): "m.4/1", "m.4/2",
"2.1.1/2", so that a unit stays readable in one piece.

Thresholds (chosen on the Mevzuat files of 2026-12-01, see tests/test_documents_split.py):
- `MIN_ARTICLES` 3: fewer is a document that quotes a provision ("MADDE 5- ..." in a genel
  yazı), not one made of articles;
- `MAX_NUMBERING_SHARE` 0.15: numbering problems (a skipped, repeated or unordered number) per
  article; above it the heads found are not the document's own sequence;
- `MIN_COVERAGE` 0.5: the units must hold at least half of the text; a genel yazı that quotes
  three articles of a regulation covers far less;
- `MIN_HEADINGS` 2 headings (numbered, or KISIM / BÖLÜM parts: 2013/11 has only parts). Numbered
  lines that break the sequence (`unplaced_heading`) do not reject the path: they stay in the
  text of the section above, which carries the warning (2024/12 has 165 for 301 headings,
  2013/11 325 for 60 parts, and their sections are sound).
"""

import bisect
import math
import re
from dataclasses import dataclass, field

from hukuk_ingest.admin_acts.split import INTRO, Split, page_lines, split_act
from hukuk_ingest.clean import clean_text
from hukuk_ingest.documents.normalize import normalize
from hukuk_ingest.quality import BAD_OCR_RATIO, MIN_TOKENS, stopword_ratio
from hukuk_ingest.statutes.split import Snapshot, split_statute
from hukuk_models.document_kunye import DUPLICATE_SEPARATOR, PART_SEPARATOR

ARTICLES, HEADINGS, WINDOWS = "articles", "headings", "windows"
PATH_ORDER = {
    "yonetmelik": (ARTICLES, HEADINGS, WINDOWS),
    "teblig": (ARTICLES, HEADINGS, WINDOWS),
    "genelge": (HEADINGS, ARTICLES, WINDOWS),
    "ic_emri": (HEADINGS, ARTICLES, WINDOWS),
    "talimat": (HEADINGS, ARTICLES, WINDOWS),
    "genel_yazi": (HEADINGS, ARTICLES, WINDOWS),
}
MIN_ARTICLES = 3
MAX_NUMBERING_SHARE = 0.15
MIN_COVERAGE = 0.5
MIN_HEADINGS = 2
WINDOW_MIN_CHARS = 4_000
WINDOW_MAX_CHARS = 6_000
MAX_UNIT_CHARS = 15_000
PART_TARGET_CHARS = 10_000
# A table of contents printed with a tab before the page number ("1.1. Genel Bilgiler\t1", Word
# documents) instead of a dot leader: rewritten with a leader so that `split_act` sees it.
TAB_TOC_MIN_LINES = 5
WINDOW_PREFIX = "b."

_NUMBERING = ("number_skipped", "number_out_of_order", "duplicate_article", "unparsed_article_no")
_TAB_TOC_RE = re.compile(r"^(\S[^\t\n]*?)\t+(\d{1,4})[ \t]*$", re.MULTILINE)
_SENTENCE_END = ".:;!?"
# A repeated article number ("4 (2)" from `split_statute`): the unit takes a suffix without a space.
_REPEAT_RE = re.compile(r"^(.*\S) \((\d+)\)$")


@dataclass
class Unit:
    """One readable piece of a document. `unit`: "m.4", "2.1.1", "b.3", "m.4/2"."""

    unit: str
    ordinal: int
    heading: str
    text: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class Tried:
    """Why a path was not taken: its name and the check that failed ("too_few:2")."""

    path: str
    reason: str


def article_unit(article_no: str) -> str:
    """ "m.4" for a numbered article; "Geçici 1", "Ek 2" stand as they are (as in the statute
    citations). The second article numbered 4 of a text is "m.4-2"."""
    if m := _REPEAT_RE.match(article_no):
        article_no = f"{m.group(1)}{DUPLICATE_SEPARATOR}{m.group(2)}"
    return f"m.{article_no}" if article_no[:1].isdigit() else article_no


def _numbering_problems(warnings: list[str]) -> int:
    return sum(1 for w in warnings if w.split(":", 1)[0] in _NUMBERING)


def try_articles(text: str) -> tuple[Snapshot | None, int, str | None]:
    """The articles of the text, the number of lines the layout normaliser rewrote, and None;
    or None and the reason the path does not hold."""
    normalized, changed = normalize(clean_text(text))
    snap = split_statute(normalized, new_rules=True)
    n = len(snap.articles)
    if n < MIN_ARTICLES:
        return None, changed, f"too_few:{n}"
    problems = _numbering_problems(snap.warnings)
    if problems > MAX_NUMBERING_SHARE * n:
        return None, changed, f"numbering:{problems}/{n}"
    covered = sum(len(a.text) for a in snap.articles)
    if covered < MIN_COVERAGE * len(normalized.strip()):
        return None, changed, f"coverage:{covered}/{len(normalized.strip())}"
    return snap, changed, None


def tab_toc(text: str) -> str:
    """A table of contents with tab-separated page numbers, rewritten with dot leaders."""
    if len(_TAB_TOC_RE.findall(text)) < TAB_TOC_MIN_LINES:
        return text
    return _TAB_TOC_RE.sub(lambda m: f"{m.group(1).rstrip()} ..... {m.group(2)}", text)


def try_headings(text: str) -> tuple[Split | None, str | None]:
    """The numbered sections of the text and None, or None and the reason the path does not
    hold."""
    split = split_act(tab_toc(text))
    numbered = [s for s in split.sections if s.section_no != INTRO]
    if len(numbered) < MIN_HEADINGS:
        return None, f"too_few:{len(numbered)}"
    covered = sum(len(s.text) for s in numbered)
    total = sum(len(ln) + 1 for page in page_lines(text) for ln in page)
    if covered < MIN_COVERAGE * total:
        return None, f"coverage:{covered}/{total}"
    return split, None


def _ends_sentence(line: str) -> bool:
    """A sentence end, also inside a closing parenthesis ("... uygulanır.)"); a bare ")" closes
    a list label or a reference ("(1)", "a)"), not a sentence."""
    line = line.rstrip(")")
    return bool(line) and line[-1] in _SENTENCE_END


def _cut_points(text: str) -> list[int]:
    """Offsets just after a paragraph end: a line break after a sentence end, or a blank line."""
    points = []
    for m in re.finditer(r"([^\n]*)\n", text):
        line = m.group(1).rstrip(" \t")
        if not line or _ends_sentence(line):
            points.append(m.end())
    return points


def _cut(text: str, starts_at: int, lo: int, hi: int, points: list[int]) -> tuple[int, bool]:
    """Where the piece that starts at `starts_at` ends: the first paragraph end at or after
    `lo` chars, else the last line break before `hi` chars (`True`: not a paragraph end)."""
    k = bisect.bisect_left(points, starts_at + lo)
    if k < len(points) and points[k] <= starts_at + hi:
        return points[k], False
    limit = starts_at + hi
    line_end = text.rfind("\n", starts_at + 1, limit)
    if line_end > starts_at:
        return line_end + 1, True
    space = text.rfind(" ", starts_at + 1, limit)
    return (space + 1 if space > starts_at else limit), True


def _pieces(text: str, lo: int, hi: int) -> list[tuple[str, bool]]:
    """`text` cut into pieces of `lo`..`hi` chars at paragraph ends where there is one; each with
    whether its end was forced inside a paragraph. The last piece may be shorter."""
    points = _cut_points(text)
    pieces: list[tuple[str, bool]] = []
    start = 0
    while len(text) - start > hi:
        end, forced = _cut(text, start, lo, hi, points)
        pieces.append((text[start:end].strip("\n"), forced))
        start = end
    pieces.append((text[start:].strip("\n"), False))
    return [(p, forced) for p, forced in pieces if p.strip()]


def windows(text: str) -> list[Unit]:
    """The text (without page furniture) as windows at paragraph ends."""
    body = "\n".join(ln for page in page_lines(text) for ln in page)
    out = []
    for k, (piece, forced) in enumerate(_pieces(body, WINDOW_MIN_CHARS, WINDOW_MAX_CHARS), 1):
        warnings = ["window", *(["cut_inside_paragraph"] if forced else [])]
        out.append(Unit(f"{WINDOW_PREFIX}{k}", k - 1, "", piece, warnings))
    return out


def split_parts(text: str) -> list[tuple[str, bool]]:
    """A unit text longer than `MAX_UNIT_CHARS` as parts of about `PART_TARGET_CHARS` (evenly
    sized, cut at paragraph ends); a shorter one as itself."""
    if len(text) <= MAX_UNIT_CHARS:
        return [(text, False)]
    count = math.ceil(len(text) / PART_TARGET_CHARS)
    size = math.ceil(len(text) / count)
    return _pieces(text, size, min(MAX_UNIT_CHARS, size + size // 2))


def part_name(unit: str, k: int) -> str:
    return f"{unit}{PART_SEPARATOR}{k}"


def looks_broken(text: str) -> bool:
    """Text whose share of Turkish function words is that of a broken text layer (quality.py)."""
    tokens, ratio = stopword_ratio(text)
    return tokens >= MIN_TOKENS and ratio is not None and ratio < BAD_OCR_RATIO
