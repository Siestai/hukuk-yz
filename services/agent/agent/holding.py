"""The hüküm haritası, checked by code: a row stays only if it stands on a source that was read,
in force on the date of the law applied, and its `condition_quote` is in that source word for
word, in the paragraph the row cites (docs/architecture.md §5.1, item 6)."""

import hashlib
import re
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

from agent.case_calc import (
    Join,
    RowThreshold,
    grouped_by_text,
    joined_by,
    row_thresholds,
    ungrouped_rows,
)
from agent.kb import GROUP_CATEGORIES
from agent.llm_schemas import HoldingDraft, RowDraft
from agent.sources import (
    ReadSource,
    checked_sub,
    citation,
    covers,
    kunye_sub,
    locate,
    named_source,
    quote_paragraph,
    quote_span,
    shown,
    valid_on,
)
from agent.topics import SourceRef
from hukuk_models.chat import CaseFacts, HoldingRow
from hukuk_models.formal_turkish import progressive_forms

# A shorter quote is found in any text and proves nothing.
MIN_QUOTE_WORDS = 3
# "bilinmiyor" in a fact value is the value of an unknown fact, said in the "-iyor" form: the row
# is a conditional branch, not a register error. Code writes it formally; any other "-iyor" form
# still drops the row.
_UNKNOWN_VALUE = re.compile(r"\b([Bb])ilinmiyor\b")
# A fact value states the fact of the case; a verdict on the rule or on a comparison ("fark
# bulunmamaktadır", "uygulanmamaktadır") is the model's legal conclusion and can contradict the
# row's result and the headline. The set is small and explicit: a difference said absent, and a
# rule said not applied, each in a listed suffix only. A fact sentence ("bilinmemektedir", dates,
# counts) matches none, and "ücret farkı bulunmamaktadır" is not caught either.
_VERDICT_VALUE = re.compile(
    r"\bfark\s+(?:bulunmamaktadır|bulunmamıştır|bulunmaz|yoktur|oluşmamaktadır|oluşmamıştır"
    r"|oluşmaz)\b|\buygulanma(?:maktadır|z|yacaktır)\b",
    re.IGNORECASE,
)
# Quoted text is a party's or a document's words, not the model's verdict, so it is masked before
# the check; the trade-off is that a verdict wrapped in quotes passes. An apostrophe inside a word
# ("Ocak'ta") opens no quote.
_QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|(?<!\w)'[^']*'(?!\w)")
# The paragraph a sub names: "4" of "4", "4-a" or "4 a"; a sub with no number names none.
_SUB_PARAGRAPH = re.compile(r"^([1-9]\d*)(?!\d)")


# Why a row drops: fixed codes, for the trace and the eval table (never the row's words).
UNREAD_SOURCE = "unread_source"
NOT_IN_FORCE = "not_in_force"
SHORT_QUOTE = "short_quote"
QUOTE_NOT_FOUND = "quote_not_found"
OTHER_PARAGRAPH = "other_paragraph"
PROGRESSIVE = "progressive"
CONCLUSION = "conclusion"
UNKNOWN_KEY = "unknown_key"


# The longest quote a dropped row keeps (in the trace only when it is in the source read).
TRACE_QUOTE_CHARS = 300
# The source_id of a dropped row that names no source read: the written text is the model's.
UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class DroppedRow:
    """A row the check dropped. `reason`, `source_id` and `condition_quote` are as the draft gave
    them: model text, for the eval only. `trace` is what may go to the trace and the log."""

    reason: str
    source_id: str
    condition_quote: str
    trace: dict[str, str | int | None]


def _trace_record(
    reason: str, source: ReadSource | None, quote: str
) -> dict[str, str | int | None]:
    """The record of a dropped row for the trace: fixed codes, counts and a short digest. The
    quote itself only when it is in the source read, i.e. statute text; a dropped quote usually
    is not, and may echo the question."""
    verbatim = source is not None and bool(quote) and locate(source, quote) is not None
    return {
        "reason": reason,
        "source_id": source.source_id if source is not None else UNRESOLVED,
        "quote": quote[:TRACE_QUOTE_CHARS] if verbatim else None,
        "quote_len": len(quote),
        "quote_sha8": hashlib.sha256(quote.encode()).hexdigest()[:8],
    }


class Verified(NamedTuple):
    rows: list[HoldingRow]
    # The rows dropped, by the code of why.
    dropped_by: dict[str, int]
    # The paragraphs of kept rows that the text read did not bear out: cited at article level.
    subs_dropped: int
    # Each row dropped, in the order of the draft.
    dropped_rows: list[DroppedRow]


def invented_keys(draft: HoldingDraft, facts: CaseFacts) -> list[str]:
    """The dependency keys of the rows that are no fact of the template (the facts are those of
    the template), each once, in the order written."""
    keys = {f.key for f in facts.facts}
    found = [k for r in draft.rows for k in r.depends_on_facts if k not in keys]
    return list(dict.fromkeys(found))


def key_feedback(invented: list[str], facts: CaseFacts) -> str:
    """What the holding model is told when its rows depend on keys the template does not have."""
    return (
        f"depends_on_facts içinde olgu listesinde olmayan anahtar: {', '.join(invented)}. "
        f"Yalnız şu anahtarları kullan: {', '.join(f.key for f in facts.facts)}; "
        "bu anahtarlara dayanmayan satır silinir."
    )


def _other_paragraph(source: ReadSource, row: RowDraft, quote: str) -> bool:
    """The row cites a paragraph, and its quote stands in another one of the text read."""
    cited = _SUB_PARAGRAPH.match(row.sub or "")
    if cited is None:
        return False
    found = quote_paragraph(source, quote, cited[1])
    return found is not None and found != cited[1]


def _with_kunye_sub(row: RowDraft) -> RowDraft:
    """The row with the paragraph of the künye in its `source_id` as its sub, when it has none."""
    if row.sub or (sub := kunye_sub(row.source_id)) is None:
        return row
    return row.model_copy(update={"sub": sub})


def _formal_value(row: RowDraft) -> str | None:
    return _UNKNOWN_VALUE.sub(r"\1ilinmemektedir", row.fact_value or "") or None


def _problems(
    row: RowDraft,
    source: ReadSource | None,
    applied_on: date,
    keys: set[str] | None,
) -> list[str]:
    """Why the row drops, as fixed codes in the order checked; empty: it stays. `source`: the
    source read the row names (`named_source`); `keys`: the facts of the template. A row on a
    source not read or not in force has no other code."""
    if source is None:
        return [UNREAD_SOURCE]
    if not valid_on(source, applied_on):
        return [NOT_IN_FORCE]
    quote = row.condition_quote.strip()
    problems = []
    if len(quote.split()) < MIN_QUOTE_WORDS:
        problems.append(SHORT_QUOTE)
    elif locate(source, quote) is None:
        problems.append(QUOTE_NOT_FOUND)
    elif _other_paragraph(source, row, quote):
        problems.append(OTHER_PARAGRAPH)
    if progressive_forms([row.condition, _formal_value(row) or ""]):
        problems.append(PROGRESSIVE)
    if _VERDICT_VALUE.search(_QUOTED.sub(" ", row.fact_value or "")):
        problems.append(CONCLUSION)
    if keys is not None and any(k not in keys for k in row.depends_on_facts):
        problems.append(UNKNOWN_KEY)
    return problems


_ROW_FEEDBACK = {
    UNREAD_SOURCE: "source_id okunan kaynak listesinde yoktur; kaynak listesindeki "
    "[source_id: ...] değerlerinden birini aynen yaz",
    SHORT_QUOTE: "condition_quote en az üç kelime olmalıdır",
    QUOTE_NOT_FOUND: "condition_quote kaynak metinde birebir geçmemektedir; "
    'kaynaktan tek ve kesintisiz bir parça olarak aynen kopyala, "[...]" veya "…" ile parça '
    "birleştirme",
    OTHER_PARAGRAPH: "condition_quote atıf yapılan fıkrada (sub) değil, başka bir fıkradadır; "
    "sub değerini alıntının bulunduğu fıkra yap",
    PROGRESSIVE: "condition veya fact_value -iyor kipindedir ({forms}); -mektedir / -maktadır "
    "kipi veya geniş zamanla yaz",
    CONCLUSION: "fact_value hukuki sonuç veya karşılaştırma yargısı taşımaktadır "
    '("fark bulunmamaktadır", "uygulanmamaktadır" gibi); yalnız olgunun kendisini yaz '
    "(bilinen değer, tarih, sayı veya bilinmemektedir), sonucu result alanına bırak",
}


def holding_feedback(
    draft: HoldingDraft, read: list[ReadSource], applied_on: date, facts: CaseFacts
) -> list[str]:
    """What the holding model is told in its one correction, for every row it can mend: an
    invented key, a source_id that names no source read, a quote that is not in the text read
    (or too short, or in another paragraph), an "-iyor" form, a verdict in the fact value. Empty: no
    row needs it. A row on a text not in force is no model error that a correction mends; it
    drops."""
    sources = {s.source_id: s for s in read}
    feedback = []
    if invented := invented_keys(draft, facts):
        feedback.append(key_feedback(invented, facts))
    for number, row in enumerate(draft.rows, start=1):
        forms = ", ".join(progressive_forms([row.condition, _formal_value(row) or ""]))
        if found := [
            _ROW_FEEDBACK[p].format(forms=forms)
            for p in _problems(
                _with_kunye_sub(row), named_source(sources, row.source_id), applied_on, None
            )
            if p in _ROW_FEEDBACK
        ]:
            feedback.append(
                f"{number}. satır ({row.source_id}, «{row.condition_quote.strip()}»): "
                f"{'; '.join(found)}; düzeltilmeyen satır silinir."
            )
    return feedback


def verify_rows(
    draft: HoldingDraft,
    read: list[ReadSource],
    applied_on: date,
    *,
    facts: CaseFacts | None = None,
    assumed: Collection[str] = (),
) -> Verified:
    """Check provenance and declared dependencies, not legal entailment.

    Dependency completeness is a model responsibility. Unrelated unknown facts do not
    invalidate a known condition; a declared unknown cannot support met/not_met. With `facts`,
    a row that depends on a key that is no fact of the template is dropped. `assumed`: the keys of
    the facts the answer takes at their ordinary value (task 29b-2); a row that depends on them
    is not made unknown for that.
    """
    sources = {s.source_id: s for s in read}
    rows = []
    dropped: Counter[str] = Counter()
    dropped_rows: list[DroppedRow] = []
    subs_dropped = 0
    values = {f.key: f for f in facts.facts} if facts is not None else {}
    keys = set(values) if facts is not None else None
    for row in draft.rows:
        source = named_source(sources, row.source_id)
        row = _with_kunye_sub(row)
        problems = _problems(row, source, applied_on, keys)
        if source is None or problems:
            dropped[problems[0]] += 1
            quote = row.condition_quote.strip()
            dropped_rows.append(
                DroppedRow(
                    problems[0],
                    row.source_id,
                    quote[:TRACE_QUOTE_CHARS],
                    _trace_record(problems[0], source, quote),
                )
            )
            continue
        quote = row.condition_quote.strip()
        fact_value = _formal_value(row)
        unresolved = fact_value != (row.fact_value or None) or any(
            key not in values or (values[key].status == "unknown" and key not in assumed)
            for key in row.depends_on_facts
        )
        result = "unknown" if unresolved and row.result in ("met", "not_met") else row.result
        subs_dropped += bool(row.sub) and checked_sub(source, row.sub, quote) is None
        cited = citation(source, sub=row.sub, quote=quote)
        rows.append(
            HoldingRow(
                condition=row.condition,
                condition_quote=cited.quote or quote,
                citation=cited,
                fact_value=fact_value,
                result=result,
                aspect=row.aspect,
            )
        )
    return Verified(rows, dict(dropped), subs_dropped, dropped_rows)


def assumed_unknown_rows(
    drafts: Sequence[HoldingDraft],
    rows: Sequence[HoldingRow],
    facts: CaseFacts,
    assumed: Collection[str],
) -> list[tuple[str, str]]:
    """The rows (`_row_key`) that stay `unknown` for no other reason than a fact assumed at its
    ordinary value (task 29b-2): the model wrote `unknown`, and every key the row declares it
    depends on is given or assumed (at least one is assumed). A row that depends on a fact that is
    neither (unknown, not assumed) is not among them: it still blocks a definite answer."""
    unknown = {f.key for f in facts.facts if f.status == "unknown"} - set(assumed)
    found: list[tuple[str, str]] = []
    for row in rows:
        if row.result != "unknown":
            continue
        quote = _row_key(row)[1]
        for draft in drafts:
            # The row the draft wrote: the same quote, else one that contains the other.
            near = [
                (d, " ".join(d.condition_quote.casefold().split()))
                for d in draft.rows
                if d.condition_quote.strip()
            ]
            match = next((d for d, t in near if t == quote), None) or next(
                (d for d, t in near if t in quote or quote in t), None
            )
            if match is not None:
                deps = set(match.depends_on_facts)
                if deps & set(assumed) and not deps & unknown:
                    found.append(_row_key(row))
                break
    return found


def _row_key(row: HoldingRow) -> tuple[str, str]:
    return row.citation.source_id, " ".join(row.condition_quote.casefold().split())


def _same_row(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """The same source, and the same quote or one quote inside the other (a correction that
    re-quotes a row longer or shorter is still that row)."""
    return a[0] == b[0] and (a[1] in b[1] or b[1] in a[1])


def union_verified(first: Verified, second: Verified) -> Verified:
    """The rows both drafts stand on: `second` (the correction) first, then the rows of `first`
    that it does not have. A row is the same row when it cites the same source with the same
    quote (whitespace and case aside), or when one quote contains the other. The condition and
    result wording are the model's and do not make a second row. So the correction can add
    rows and mend wording but never
    lower the number of valid rows. What was dropped (`dropped_by`, `dropped_rows`, `subs_dropped`)
    is the correction's: it is the draft the model made last, and the trace counts the rows
    of both drafts separately."""
    rows = list(second.rows)
    have = [_row_key(r) for r in rows]
    for row in first.rows:
        if not any(_same_row(_row_key(row), k) for k in have):
            have.append(_row_key(row))
            rows.append(row)
    return Verified(rows, second.dropped_by, second.subs_dropped, second.dropped_rows)


def thresholds_of(
    drafts: Sequence[HoldingDraft], rows: Sequence[HoldingRow], read: list[ReadSource]
) -> tuple[list[tuple[int, RowThreshold]], Counter[str]]:
    """The verified thresholds of the kept rows (task 154c), each with the number of its row
    (1-based), and the codes of those dropped. A kept row's thresholds are those of the draft row
    it was kept from (the same source and quote; the last draft first); each is kept only if the
    row's verified quote writes its number with its unit (`case_calc.threshold_problem`). A group
    id is scoped to its draft: "A" of the first draft and "A" of the correction are not one
    alternative."""
    sources = {s.source_id: s for s in read}
    found: list[tuple[int, RowThreshold]] = []
    dropped: Counter[str] = Counter()
    for number, kept in enumerate(rows, start=1):
        key = _row_key(kept)
        for index, draft in reversed(list(enumerate(drafts))):
            match = next(
                (
                    r
                    for r in draft.rows
                    if (source := named_source(sources, r.source_id)) is not None
                    and _same_row(
                        (source.source_id, " ".join(r.condition_quote.casefold().split())), key
                    )
                ),
                None,
            )
            if match is not None:
                verified, lost = row_thresholds(match, kept, scope=index)
                found += [(number, t) for t in verified]
                dropped.update(lost)
                break
    return _grouped_by_text(found, rows, sources), dropped


def _grouped_by_text(
    found: list[tuple[int, RowThreshold]],
    rows: Sequence[HoldingRow],
    sources: dict[str, ReadSource],
) -> list[tuple[int, RowThreshold]]:
    """`found` with group ids from the source's words (task 154d) when the model gave none: the
    threshold rows are several, none has a group id, all cite one source read, and their quotes
    stand in one passage of it; each row is joined to the next by the text between their quotes
    (`case_calc.joined_by`). Otherwise `found` as it was."""
    numbers = list(dict.fromkeys(n for n, _ in found))
    ids = {t.source_id for _, t in found}
    if len(numbers) < 2 or len(ids) != 1 or any(t.group is not None for _, t in found):
        return found
    source = sources.get(ids.pop())
    if source is None:
        return found
    spans = {n: quote_span(source, rows[n - 1].condition_quote) for n in numbers}
    located = {n: span for n, span in spans.items() if span is not None}
    if len(located) != len(numbers):
        return found
    order = sorted(numbers, key=lambda n: located[n])
    gaps: list[Join | None] = []
    for first, second in zip(order, order[1:], strict=False):
        (passage, _, end), (other, start, _) = located[first], located[second]
        text = source.passages[passage].text
        gaps.append(joined_by(text[end:start]) if passage == other and end <= start else None)
    return grouped_by_text([(n, t) for n in order for m, t in found if m == n], gaps)


def is_thin(rows: list[HoldingRow], *, rule_map: bool = False) -> bool:
    """A draft that may have judged away the conditions the question asks for (task 25d): fewer
    than two applicable rows together with a `not_applicable` row (or no row at all), or more than
    half of the rows `not_applicable`. One `met` row alone is a legitimate one-condition answer.
    Applicable: any result but `not_applicable`.

    A map of rules (`rule_map`, a `bilgi` question, task 26b) judges nothing, so no row is
    `not_applicable`: it is thin with fewer than two rows, a rule told by one condition at most.
    The caller asks for the correction only when a statute (or a required source) was shown."""
    if rule_map:
        return len(rows) < 2
    not_applicable = sum(r.result == "not_applicable" for r in rows)
    applicable = len(rows) - not_applicable
    return (applicable < 2 and (not_applicable > 0 or not rows)) or not_applicable * 2 > len(rows)


# The longest condition quote put back into the correction prompt.
MAX_FEEDBACK_QUOTE_CHARS = 300


def grouping_feedback(
    thresholds: Sequence[tuple[int, RowThreshold]], rows: Sequence[HoldingRow]
) -> str | None:
    """What the holding model is told when the thresholds of its rows cannot be grouped into
    alternatives (task 154d; `case_calc.ungrouped_rows`): which rows lack a group id and how to
    give one. None: nothing is ambiguous."""
    if not (numbers := ungrouped_rows(thresholds)):
        return None
    quoted = "; ".join(
        f"«{rows[n - 1].condition_quote.strip()[:MAX_FEEDBACK_QUOTE_CHARS]}»" for n in numbers
    )
    return (
        f"Sayısal eşik yazılan şu satırların alternative kimliği yoktur: {quoted}. Eşik yazdığın "
        'her satıra alternative kimliği ver: birlikte aranan koşullara ("ve") aynı kimliği, '
        'birbirinin seçeneği olan koşullara ("veya", "ya da") ayrı kimlikleri yaz; tek seçenek '
        'varsa "A" yaz. Kimliği belirsiz kalan eşik hesaba girmez.'
    )


RULE_MAP_THIN = (
    "Kural haritası dar kaldı (iki satırdan az). Kaynaklarda sorulan kuralın koşullarını, "
    "istisnalarını ve sonucunu ayrı satırlar olarak yaz; her satırın alıntısı kaynaktan birebir "
    "olmalıdır. Önceki geçerli satırlar korunur."
)


def thin_feedback(rows: list[HoldingRow], *, rule_map: bool = False) -> str:
    """The correction told to a thin draft: the rows judged not applicable are to be re-checked;
    a thin map of rules is told to write the conditions of the rule as rows."""
    if rule_map:
        return RULE_MAP_THIN
    judged = "; ".join(
        f"{r.citation.source_id} («{r.condition_quote.strip()[:MAX_FEEDBACK_QUOTE_CHARS]}»)"
        for r in rows
        if r.result == "not_applicable"
    )
    return (
        "Hüküm haritası dar kaldı (geçerli satır az ya da satırların çoğu not_applicable)."
        + (f" not_applicable dediğin satırlar: {judged}." if judged else "")
        + " Bu satırları olgulara ve soruya göre yeniden değerlendir; kaynaklardaki ilgili "
        "diğer koşulları da satır yap. Soru genel bir koşul sorusu ise ve koşulun karşısına "
        "koyacak olgu yoksa koşul 'uygulanmaz' değildir: satırı koşul olarak yaz "
        "(olgu bilinmemektedir ise result=unknown). Önceki geçerli satırlar korunur."
    )


# What the holding model is shown of the sources read (task 25c). Before it the model got every
# source read (53 sources, 104-157k tokens in IB-001). A character is about a third of a token in
# Turkish legal text, the ratio the estimate uses; it is an estimate, not a tokenizer count.
CHARS_PER_TOKEN = 3
# The total the holding map input is held to, as tokens and as the characters they stand for.
HOLDING_INPUT_TOKENS = 30_000
HOLDING_INPUT_CHARS = HOLDING_INPUT_TOKENS * CHARS_PER_TOKEN
# One source, at most: a source the template requires (or the question names), and one a free
# search found. The first is the genelge section the rule stands in; the second is context.
HOLDING_MUST_READ_CHARS = 15_000
HOLDING_FREE_CHARS = 4_000
# A source is shown cut to what is left of the total only if at least this much is left.
MIN_CUT_CHARS = 1_000
# The order sources are put in, and so cut in: required ones first, then by source type in the
# order of the grouped search (K10, decisions last); a type it does not have comes last.
_TYPE_ORDER = {c: n for n, c in enumerate(GROUP_CATEGORIES)}


@dataclass(frozen=True)
class Cut:
    """A source that the holding input shows less of (or nothing of): the künye and the
    characters before and after; `after` 0 is a source left out."""

    ref: str
    category: str
    before: int
    after: int


class HoldingInput(NamedTuple):
    sources: list[ReadSource]
    # Estimated tokens of the passages shown (`CHARS_PER_TOKEN`); the instructions and the facts
    # are a few thousand more.
    tokens: int
    cut: list[Cut]
    # The required sources left out altogether (no room even for `MIN_CUT_CHARS` of them): the
    # answer must say they were not read, never drop them silently.
    left_out: list[str]


def _chars(source: ReadSource) -> int:
    return sum(len(p.text) for p in source.passages)


def _fair_limit(sizes: list[int], total: int) -> int:
    """The per-source limit L at which `sum(min(size, L))` fits `total` (water-filling: a short
    source keeps all it has and leaves its room to the longer ones)."""
    left, count = total, len(sizes)
    for size in sorted(sizes):
        if size * count <= left:
            left -= size
            count -= 1
        else:
            return left // count
    return max(sizes, default=0)


def holding_input(read: list[ReadSource], must_read: list[SourceRef]) -> HoldingInput:
    """The sources the holding model is shown: required ones first (in the order read), then
    statutes, regulations, genelge sections, general letters and decisions; each cut to its
    per-source limit and all of them to the total. Room is reserved for the required sources
    first (when they alone exceed the total they share it evenly), so the free sources shrink
    before any required one. A required source that still has no room is listed in `left_out`;
    what is cut is recorded."""

    def required(source: ReadSource) -> bool:
        return any(covers(source.ref, r.ref) for r in must_read)

    ordered = sorted(
        read, key=lambda s: (not required(s), _TYPE_ORDER.get(s.category, len(_TYPE_ORDER)))
    )
    must = [min(_chars(s), HOLDING_MUST_READ_CHARS) for s in ordered if required(s)]
    must_limit = HOLDING_MUST_READ_CHARS
    if sum(must) > HOLDING_INPUT_CHARS:
        # Not so little of one that it is not worth showing: past that, the later ones go.
        must_limit = max(_fair_limit(must, HOLDING_INPUT_CHARS), MIN_CUT_CHARS)
    left = HOLDING_INPUT_CHARS
    shown_sources: list[ReadSource] = []
    cut: list[Cut] = []
    left_out: list[str] = []
    for source in ordered:
        before = _chars(source)
        is_required = required(source)
        limit = min(must_limit if is_required else HOLDING_FREE_CHARS, left)
        # Nothing to show of an empty source; otherwise a source is not worth showing in a few
        # lines, so it is left out and the room goes on.
        if before == 0:
            view = None
        else:
            view = shown(source, limit) if limit >= min(MIN_CUT_CHARS, before) else None
        after = _chars(view) if view is not None else 0
        if view is not None and after > 0:
            shown_sources.append(view)
            left -= after
        elif is_required and before > 0:
            left_out.append(source.ref)
        if after < before:
            cut.append(Cut(source.ref, source.category, before, after))
    return HoldingInput(
        shown_sources, (HOLDING_INPUT_CHARS - left) // CHARS_PER_TOKEN, cut, left_out
    )
