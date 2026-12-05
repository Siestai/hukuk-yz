"""What the agent has read (md. 25): the sources the answer may cite.

The list is written by code from what the knowledge base returned, never by a model. A citation
is built from a read source: its künye, label and status are the source's own, so a model can
pick a source but cannot make one up.
"""

import re
from collections.abc import Iterable
from datetime import date

from pydantic import BaseModel

from agent.kb import KbHit
from agent.kunye import decision_kunye
from hukuk_models import Band, LegalStatus, SourceKind
from hukuk_models.chat import (
    CitationCategory,
    CitationRef,
    ReadSources,
    ReviewStatus,
    Verification,
)
from hukuk_models.document_kunye import whole_citation

# "4857 m.18/1" -> ("4857 m.18", "/1"); a künye without a statute article is its own base.
_STATUTE_REF = re.compile(r"^(?P<base>\d+ m\.\d+(?:\s?[A-Za-z])?)(?P<sub>/.+)?$")
_WORD = re.compile(r"\S+")
# The number of a paragraph, at the start of its line: "(1) Otuz veya daha fazla işçi ...".
_PARAGRAPH = re.compile(r"(?m)^[ \t]*\(([1-9]\d*)\)")
# The glyphs of one mark, read as one in a quote: the genelges are typeset ("re’sen", “...”, "–"),
# a model writes the plain mark. One character for one, so the offsets stay those of the text.
_MARKS = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u02bc": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u00ab": '"',
        "\u00bb": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2011": "-",
    }
)


class Passage(BaseModel):
    # Offset of `text` in the full text of the source; None when the knowledge base gave none.
    char_start: int | None
    text: str


class ReadSource(BaseModel):
    source_id: str
    category: CitationCategory
    title: str
    ref: str
    review_status: ReviewStatus
    band: Band | None = None
    verification: Verification
    valid_from: date | None
    valid_to: date | None
    passages: list[Passage]
    complete: bool = False
    # Task 27c: the kind of a document unit or genelge section, the document's legal status.
    kind: SourceKind | None = None
    legal_status: LegalStatus | None = None


# The type of a source as the answer names it (task 27c): by its kind where it has one, else by
# its category.
TYPE_LABELS: dict[str, str] = {
    "statute": "Kanun",
    "regulation": "Yönetmelik",
    "admin_act": "Genelge",
    "general_letter": "Genel yazı",
    "decision": "Karar",
    "yonetmelik": "Yönetmelik",
    "teblig": "Tebliğ",
    "genelge": "Genelge",
    "ic_emri": "İç emri",
    "talimat": "Talimat",
    "genel_yazi": "Genel yazı",
}
# How a repealed document is named wherever it is cited; `bilinmiyor` is not named in the answer
# (the source card and the trace show it).
REPEALED_LABEL = "mülga"


def type_label(source: ReadSource) -> str:
    """ "Kanun", "Yönetmelik", "Tebliğ", "Genelge", "Genel yazı", "Karar"; the category for a type
    with no label."""
    return TYPE_LABELS.get(source.kind or "", TYPE_LABELS.get(source.category, source.category))


# What the models are shown of one source, at most; the rest counts as not read.
MAX_SOURCE_CHARS = 6000
# Of a statute article or genelge section the template names by its künye: a long genelge
# section (2020/8 m.2.8.1 is 17k characters) holds its rule past the common limit.
MAX_NAMED_SOURCE_CHARS = 20000


def split_ref(ref: str) -> tuple[str, str]:
    """Splits "4857 m.18/1" into ("4857 m.18", "/1"): the article and the paragraph part."""
    found = _STATUTE_REF.match(ref.strip())
    if found is None:
        return ref.strip(), ""
    return found["base"], found["sub"] or ""


def _key(ref: str) -> str:
    return " ".join(ref.replace("İ", "i").replace("I", "ı").lower().split())


def named_source(sources: dict[str, ReadSource], written: str) -> ReadSource | None:
    """The source read that a model names in a `source_id`: by its id, or by its künye ("5510
    m.36", also with a paragraph: "5510 m.36/1") when exactly one source read has that künye.
    None: it names no source read."""
    if (source := sources.get(written.strip())) is not None:
        return source
    wanted = split_ref(_key(written))[0]
    found = [s for s in sources.values() if _key(s.ref) == wanted]
    return found[0] if len(found) == 1 else None


def kunye_sub(written: str) -> str | None:
    """The paragraph of a künye written as a `source_id` ("4": "4857 m.18/4"); None without one.
    It is a claim like a written `sub`: `checked_sub` decides whether it is cited."""
    found = re.fullmatch(r"/([1-9]\d*)", split_ref(_key(written))[1])
    return found[1] if found else None


def covers(hit_ref: str, wanted: str) -> bool:
    """`hit_ref` is the künye wanted or a part of it ("4857 m.18" covers "4857 m.18/1"). A
    decision künye is the same decision by its court, esas and karar number, however written."""
    if (want_decision := decision_kunye(wanted)) is not None:
        return decision_kunye(hit_ref) == want_decision
    hit, want = _key(hit_ref), _key(split_ref(wanted)[0])
    return hit == want or hit.startswith((want + "/", want + " "))


def as_read_source(hit: KbHit) -> ReadSource | None:
    """The hit as a read source; None when none of its passages came with text."""
    passages = [
        Passage(char_start=m.char_start, text=m.text) for m in hit.matches if m.text is not None
    ]
    if not passages:
        return None
    return ReadSource(
        source_id=hit.source_id,
        category=hit.category,
        title=hit.title,
        ref=hit.ref,
        review_status=hit.review_status,
        band=hit.band,
        verification=hit.verification or "not_applicable",
        valid_from=hit.valid_from,
        valid_to=hit.valid_to,
        passages=passages,
        complete=hit.complete,
        kind=hit.kind,
        legal_status=hit.legal_status,
    )


def merge(read: Iterable[ReadSource], new: Iterable[ReadSource]) -> list[ReadSource]:
    """`read` plus `new`; a source read twice keeps each of its passages once."""
    merged = {s.source_id: s.model_copy(deep=True) for s in read}
    for source in new:
        have = merged.get(source.source_id)
        if have is None:
            merged[source.source_id] = source.model_copy(deep=True)
            continue
        if source.complete and not have.complete:
            merged[source.source_id] = source.model_copy(deep=True)
            continue
        if have.complete:
            continue
        seen = {(p.char_start, p.text) for p in have.passages}
        have.passages += [p for p in source.passages if (p.char_start, p.text) not in seen]
    return list(merged.values())


def shown(source: ReadSource, limit: int = MAX_SOURCE_CHARS) -> ReadSource:
    """`source` cut to what a model is shown of it (`limit` characters), so that the sources
    "read" are the texts that were put before the model and no more."""
    left = limit
    passages = []
    for passage in source.passages:
        if left <= 0:
            break
        passages.append(passage.model_copy(update={"text": passage.text[:left]}))
        left -= len(passage.text)
    return source.model_copy(
        update={"passages": passages, "complete": source.complete and passages == source.passages}
    )


def _found(source: ReadSource, quote: str) -> tuple[Passage, re.Match[str]] | None:
    pattern = _quote_pattern(quote)
    if pattern is None:
        return None
    for passage in source.passages:
        if (found := pattern.search(passage.text.translate(_MARKS))) is not None:
            return passage, found
    return None


def locate(source: ReadSource, quote: str) -> tuple[int | None, int | None] | None:
    """Where `quote` stands in the text read of `source`, matching it word for word (the white
    space and the glyph of a quotation mark, apostrophe or dash may differ). None: it is not
    there. The offsets are into the source's full text and are None when the passage had no
    offset."""
    if (where := _found(source, quote)) is None:
        return None
    passage, found = where
    if passage.char_start is None:
        return None, None
    return passage.char_start + found.start(), passage.char_start + found.end()


def quote_span(source: ReadSource, quote: str) -> tuple[int, int, int] | None:
    """The index of the passage `quote` stands in (as `locate` finds it) and its offsets in that
    passage's text; None: it is not there."""
    if (where := _found(source, quote)) is None:
        return None
    passage, found = where
    return source.passages.index(passage), found.start(), found.end()


def source_quote(source: ReadSource, quote: str) -> str | None:
    """`quote` in the words of the text read (`locate`), its white space made single."""
    if (where := _found(source, quote)) is None:
        return None
    passage, found = where
    return " ".join(passage.text[found.start() : found.end()].split())


def _quote_pattern(quote: str) -> re.Pattern[str] | None:
    words = _WORD.findall(quote.translate(_MARKS))
    if not words:
        return None
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words) + r"(?!\w)")


def quote_paragraph(source: ReadSource, quote: str, cited: str | None = None) -> str | None:
    """The number of the paragraph of the text read that `quote` stands in: `cited` when it is
    there, else the first one it is in. None: the quote is not there, or the passage it is in
    has no paragraph marker before it (a passage cut out of the middle of a paragraph does not
    say which one it is)."""
    pattern = _quote_pattern(quote)
    if pattern is None:
        return None
    paragraph = (
        source.model_copy(update={"passages": _paragraphs(source, cited)}) if cited else None
    )
    if paragraph is not None and locate(paragraph, quote) is not None:
        return cited
    for passage in source.passages:
        found = pattern.search(passage.text.translate(_MARKS))
        if found is None:
            continue
        before = [m[1] for m in _PARAGRAPH.finditer(passage.text) if m.start() <= found.start()]
        return before[-1] if before else None
    return None


def _paragraphs(source: ReadSource, sub: str) -> list[Passage]:
    passages = []
    for passage in source.passages:
        markers = list(_PARAGRAPH.finditer(passage.text))
        for index, marker in enumerate(markers):
            if marker[1] != sub:
                continue
            end = markers[index + 1].start() if index + 1 < len(markers) else len(passage.text)
            passages.append(
                Passage(
                    char_start=passage.char_start + marker.end()
                    if passage.char_start is not None
                    else None,
                    text=passage.text[marker.end() : end],
                )
            )
    return passages


def checked_sub(source: ReadSource, sub: str | None, quote: str | None = None) -> str | None:
    """Keep only a numeric paragraph whose read text contains the quote.

    Lettered clauses require their own boundaries; until the KB supplies those, cite the
    article instead of inferring a clause from its paragraph marker (md. 25).
    """
    if not sub or not re.fullmatch(r"[1-9]\d*", sub):
        return None
    passages = _paragraphs(source, sub)
    paragraph = source.model_copy(update={"passages": passages})
    return sub if passages and (quote is None or locate(paragraph, quote) is not None) else None


def valid_on(source: ReadSource, day: date) -> bool:
    """The text of `source` is in force on `day`; valid_to is exclusive, as in task 14."""
    return (source.valid_from is None or source.valid_from <= day) and (
        source.valid_to is None or day < source.valid_to
    )


def citation(
    source: ReadSource,
    *,
    sub: str | None = None,
    quote: str | None = None,
    used_for: str | None = None,
) -> CitationRef:
    """A citation of `source`, with `sub` ("1": the paragraph) and `quote` if given, in the words
    of the source. The caller has checked the quote with `locate`."""
    sub = checked_sub(source, sub, quote)
    suffix = f"/{sub}" if sub else ""
    start = end = None
    quote_source = (
        source.model_copy(update={"passages": _paragraphs(source, sub)}) if sub else source
    )
    if quote is not None and (where := locate(quote_source, quote)) is not None:
        start, end = where
    if quote is not None:
        quote = source_quote(quote_source, quote) or quote
    repealed = f" ({REPEALED_LABEL})" if source.legal_status == "mulga" else ""
    return CitationRef(
        source_id=source.source_id,
        category=source.category,
        label=source.title + suffix + repealed,
        ref=source.ref + suffix,
        review_status=source.review_status,
        band=source.band,
        verification=source.verification,
        valid_from=source.valid_from,
        valid_to=source.valid_to,
        kind=source.kind,
        legal_status=source.legal_status,
        quote=quote,
        char_start=start,
        char_end=end,
        used_for=used_for,
    )


def unit_of(source: ReadSource) -> str:
    """What counts as one source read: a document unit read in parts ("<key> m.4/1", "<key>
    m.4/2") is one, its whole unit ("<key> m.4"); any other source is its own record."""
    if source.category in ("regulation", "general_letter"):
        return whole_citation(source.ref) or source.source_id
    return source.source_id


def summarize(read: Iterable[ReadSource]) -> ReadSources:
    """ "Okunanlar": every source read, once, with the counts per category; the parts of one
    document unit are listed each but counted once (`unit_of`)."""
    read = list(read)
    items = [citation(s) for s in read]

    def count(category: str) -> int:
        return len({unit_of(s) for s in read if s.category == category})

    return ReadSources(
        statute_articles=count("statute"),
        decisions=count("decision"),
        admin_acts=count("admin_act"),
        regulations=count("regulation"),
        general_letters=count("general_letter"),
        items=items,
    )
