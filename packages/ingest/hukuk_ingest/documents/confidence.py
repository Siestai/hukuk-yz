"""Confidence band of a unit of `hukuk-ingest documents` (task 27b), one table:

- `low`: the text itself may be wrong or missing: an OCR text the scan flagged for quality, a
  unit whose text looks broken, a page without text;
- `medium`: the text is sound but its place, structure or date is uncertain: a window (no
  structure), a cut inside a paragraph, a numbering problem, a heading out of sequence, an OCR
  text, a lost glyph, a text above the first article that is more than a heading block, an amended
  section, a note-like passage that could not be read as an amendment note (its start date may then
  be too early). `admin_acts.confidence` makes the last one `low`; here it is `medium`: in the
  genelges beyond 2018/38 and 2020/8 most of them are mentions of other genelges in parentheses
  (2011/13: 24 of 31 windows), not amendment notes, and `low` would leave 2011/13, 2013/11 and
  2016/21 unreadable;
- `high`: none of these.

`low` wins over `medium`, `medium` over `high`; a warning may carry a detail after a colon. Codes
missing here are informational (a part of a long unit, an assumed or unknown date, a layout the
normaliser rewrote). These rules apply to every unit this command writes, genelge sections
included; the two genelges loaded by `hukuk-ingest admin-acts` (2018/38, 2020/8) keep theirs
(`admin_acts.confidence`).
"""

from collections.abc import Iterable

from hukuk_ingest.statutes.confidence import HIGH, LOW, MEDIUM, code

RULES: dict[str, str] = {
    # the text may be wrong or missing
    "ocr_quality": LOW,
    "broken_text": LOW,
    "page_without_text": LOW,
    # structure caveats
    "window": MEDIUM,
    "cut_inside_paragraph": MEDIUM,
    "number_skipped": MEDIUM,
    "number_out_of_order": MEDIUM,
    "duplicate_article": MEDIUM,
    "unparsed_article_no": MEDIUM,
    "unplaced_heading": MEDIUM,
    "closing_not_found": MEDIUM,
    "heading_suspect": MEDIUM,
    "section_title_guess": MEDIUM,
    "footnote_marker_not_found": MEDIUM,
    "repealed_text_retained": MEDIUM,
    "ref_mismatch": MEDIUM,
    "text_before_first_article": MEDIUM,
    # sound text with a caveat
    "ocr_text": MEDIUM,
    "lost_glyph": MEDIUM,
    "amended_in_place": MEDIUM,
    "unparsed_amendment_note": MEDIUM,
    "ancestor_amended": MEDIUM,
}
_ORDER = {LOW: 0, MEDIUM: 1, HIGH: 2}


def band(warnings: Iterable[str]) -> str:
    return min((RULES.get(code(w), HIGH) for w in warnings), key=_ORDER.__getitem__, default=HIGH)


def reasons(warnings: Iterable[str]) -> list[str]:
    """The warning codes that lowered the band."""
    return sorted({code(w) for w in warnings if RULES.get(code(w), HIGH) != HIGH})
