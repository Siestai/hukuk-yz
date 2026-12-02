"""Article-head layout of regulations, normalised for the statute splitter (task 27b).

`statutes.split.split_statute` reads an article head only at the start of a line, with a space
between the word and the number ("MADDE 4 –"). Regulation PDFs print three other layouts:

* the word glued to the number: "MADDE1 –", "GEÇİCİMADDE1 –";
* the heading and the head on one line: "Kapsam MADDE 2 –(1) ...", "Amaç Madde 1 — ...";
* the head after the last sentence of the previous article, the heading between them:
  "... uygulanır. Kısmi Süreli Çalışmalarda İzin Madde 13 — ...".

Each line is rewritten so that the head starts a line of its own and the heading stands on the
line before it. An OCR text may also read the digits of a head number as letters ("Madde l —",
"Madde I —", "MADDE 1O –": l and I for 1, O for 0); the number is read back as digits when a
head dash follows it. Nothing else changes: the words of the text stay as they are.
"""

import re

# A head inside a line: what may precede it is any text, what follows is the dash of a head.
_HEAD = (
    r"(?:(?:GEÇİCİ|Geçici|EK|Ek)\s+)?(?:MADDE|Madde)\s+\d{1,3}"
    r"(?:\s*/\s*[A-Za-zÇĞİÖŞÜçğıöşü])?\s*[-–—]"
)
# Not between "GEÇİCİ" / "EK" and "MADDE": that is one head.
_INLINE_HEAD_RE = re.compile(rf"(?<=\S)(?<!GEÇİCİ)(?<!Geçici)(?<!\bEK)(?<!\bEk)\s+(?={_HEAD})")
_GLUED_RE = re.compile(r"(?<![^\W\d_])(GEÇİCİ|EK)?\s*MADDE(?=\d)")
# The last sentence end in the text before a head: what follows it is the heading.
_SENTENCE_END_RE = re.compile(r"[.;:)](?=\s+[A-ZÇĞİÖŞÜ])")
# A head number with OCR letters for digits: followed by the dash of a head, at least one letter.
_OCR_NUMBER_RE = re.compile(
    r"(?<![^\W\d_])((?:GEÇİCİ\s+|Geçici\s+|EK\s+|Ek\s+)?(?:MADDE|Madde)\s+)"
    r"(?=[0-9lIO]*[lIO])([0-9lIO]{1,3})(?=\s*[-–—])"
)
_OCR_DIGITS = str.maketrans({"l": "1", "I": "1", "O": "0"})
# A heading is short: a longer tail is the article text, not a heading.
MAX_HEADING_CHARS = 120


def _unglue(line: str) -> str:
    """ "MADDE1" -> "MADDE 1", "GEÇİCİMADDE1" -> "GEÇİCİ MADDE 1"."""
    return _GLUED_RE.sub(lambda m: f"{m.group(1)} MADDE " if m.group(1) else "MADDE ", line)


def ocr_digits(line: str) -> str:
    """ "Madde l —" -> "Madde 1 —", "MADDE 1O –" -> "MADDE 10 –"; a number that would start with
    0 is left alone."""

    def fix(m: re.Match[str]) -> str:
        number = m.group(2).translate(_OCR_DIGITS)
        return m.group(0) if number.startswith("0") else m.group(1) + number

    return _OCR_NUMBER_RE.sub(fix, line)


def _split_heading(before: str) -> list[str]:
    """The text before a head as lines: the sentence it closes and the heading after it."""
    ends = list(_SENTENCE_END_RE.finditer(before))
    if not ends:
        return [before]
    cut = ends[-1].end()
    heading = before[cut:].strip()
    if not heading or len(heading) > MAX_HEADING_CHARS:
        return [before]
    return [before[:cut].rstrip(), heading]


def normalize_line(line: str) -> list[str]:
    """One line of the text as one or more lines, each article head at the start of one."""
    line = _unglue(ocr_digits(line))
    parts = _INLINE_HEAD_RE.split(line)
    if len(parts) == 1:
        return [line]
    # Every part but the last is followed by another head on the same line: its tail may be the
    # heading of that head.
    out = _split_heading(parts[0].rstrip()) if parts[0].strip() else []
    for part in parts[1:-1]:
        out += _split_heading(part.rstrip())
    out.append(parts[-1])
    return out


def normalize(text: str) -> tuple[str, int]:
    """The text with every article head at the start of a line, and how many lines changed."""
    out: list[str] = []
    changed = 0
    for line in text.split("\n"):
        new = normalize_line(line)
        if new != [line]:
            changed += 1
        out += new
    return "\n".join(out), changed
