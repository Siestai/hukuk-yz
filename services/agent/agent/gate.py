"""The citation gate (docs/architecture.md §5.1) and the rules an answer must keep, in pure code.

The draft model names sources and words; this module turns the draft into an `Answer` or says
why it cannot: a citation to a source that was not read, or not in force on the date of the law
applied, is dropped (md. 25); a point left with no citation is dropped; a "-iyor" form, a headline
that rests on no verified holding row, a `definite` answer with an unknown critical fact, or a
`conditional` one that does not say what it depends on is refused. The last draft, made after the
correction, loses only its points and branches with a sentence in the "-iyor" form, and such
sentences of its gerekçe, unless the answer loses its meaning (an informal headline does).

Headline support is structural only: the headline names verified rows that can carry it. Whether
its words say what those rows say is not checked here (no LLM judge in task 19).

Task 26d adds two rules. A question that asks the conditions of a right and not its procedure
(`asked_aspects`) may not rest its headline on a `usul` row, nor a point on `usul` row quotes
alone: the draft is corrected once, then such a point drops and such a headline row is not
counted. And a source the template requires to be cited (`must_cite`, read and in its branch) is
cited by a point or a branch: the draft is corrected once, then the answer passes and the trace
names it (`uncited_required`).

Task 154d: a branch (`missing_info`) on a fact the case gives (known, or said not to apply) is
noise, a rule the case does not fall under: it drops from every draft, of a conditional answer
only while another branch stays.

Task 29b-2: a case answer may rest on the assumptions the intake listed (`Assumption`): a fact one
of them closes does not stop a `definite` answer (not as an unknown critical fact, not as a holding
row that is unknown for it alone), but then the answer states the assumption, one line each, and a
`definite` answer with assumptions listed never shows none. Branches (`missing_info`) are at most
two: the draft is corrected once, then the first two stay. A `bilgi` answer shows no holding map
and may carry "önemli farklar" (`differences`), each with its source.

Task 154c: a case whose numbers code computed (`agent.case_calc`) may state no other number of
missing days and no other future date than computed (or written in the question, the facts or the
sources): the draft is corrected once, then such a point or branch drops, such a sentence of the
gerekçe drops, and such a headline is refused. With nothing computed, any such number is refused.
"""

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from hukuk_calc.money import amounts_in
from pydantic import BaseModel, ValidationError

from agent.amount_calc import TITLES as AMOUNT_TITLES
from agent.case_calc import CaseCalc, mismatch_feedback, wrong_numbers
from agent.facts import Assumption, critical_unknown
from agent.holding import _row_key, _same_row
from agent.llm_schemas import CitationPick, DraftOutput, MissingDraft
from agent.sources import (
    ReadSource,
    checked_sub,
    citation,
    covers,
    kunye_sub,
    locate,
    named_source,
    summarize,
    valid_on,
)
from agent.topics import Topic, alias_form, dates_in
from hukuk_models.chat import (
    ASSUMPTION_MAX_CHARS,
    MAX_MISSING_INFO,
    Answer,
    AnswerAssumption,
    AnswerPoint,
    AnswerStatus,
    Calculation,
    CaseFacts,
    CitationRef,
    FactChip,
    HoldingMap,
    HoldingRow,
    MissingInfo,
    QuestionType,
    SourceGap,
)
from hukuk_models.formal_turkish import progressive_forms

NOT_ANSWERED = "Doğrulanmış kaynakla cevap verilemedi."
# Decision K1: an answer whose every citation is to a source no reviewer has approved says so.
ONLY_UNREVIEWED = (
    "Cevabın dayandığı kaynakların tamamı onaysızdır (test); uzman incelemesinden geçmemiştir."
)
_SENTENCE_END = re.compile(r"[.!?…]+\s+")
# A period after these (or after a number: "2. fıkra") does not end a sentence.
_ABBREVIATIONS = frozenset(
    {"m", "md", "s", "sy", "vb", "vs", "bkz", "örn", "no", "f", "b", "c", "rg", "yön", "çev"}
)
SCHEMA_FAILED = "taslak istenen şemaya uymamıştır"
# The note of a `general` answer: the rule, not a case (task 26b).
GENERAL_NOTE = "Genel kural açıklamasıdır; somut olayda sonuç olgulara göre değişir."
DATE_ASSUMED_NOTE = "Olay tarihi bilinmediğinden bugünün tarihindeki metin esas alınmıştır."
# A headline that frames a rule as a case: a case named ("somut olayda"), or facts said missing
# ("bilinmediğinden", "belirtilmemiştir", "verdiğiniz bilgiler"). "belirlenememektedir" is such a
# frame only next to a fact, a case or information: "... asgari ücretin altında
# belirlenememektedir" is a rule.
_CASE_FRAME = re.compile(
    r"somut\s+olay|bilinmediğinden|bilinmemekte|bilinmemesi|bilinmeyen\s+olgu"
    r"|belirtilmediğinden|belirtilmemiş|verdiğiniz\s+bilgi|eksik\s+bilgi"
)
_UNDETERMINED = re.compile(r"belirlenememekte|belirlenemediğinden|belirlenemez")
_CASE_WORD = re.compile(r"(?<!\w)(?:olay|olgu|bilgi)\w*")


class GateDrops(BaseModel):
    """What the gate removed, for the trace and the eval table."""

    citations: int = 0
    points: int = 0
    rows: int = 0
    # Of the last draft: the gerekçe sentences in the "-iyor" form, and the branches dropped.
    sentences: int = 0
    branches: int = 0
    # The paragraphs of kept citations the text read did not bear out: cited at article level.
    subs: int = 0
    # Of the last draft (task 26d): the points resting on `usul` rows alone and the `usul` rows
    # named as the headline's basis, in a question about conditions.
    usul: int = 0
    # The branches on a fact the case gives (task 154d): a known fact has no other value to branch
    # on; dropped from every draft (of a conditional one only while another branch stays).
    known: int = 0


class GateCited(BaseModel):
    """The citations of an answer by the review status of their source: an unreviewed one is a
    test source (decision K1)."""

    approved: int = 0
    unreviewed: int = 0


def cited_by_status(answer: Answer) -> GateCited:
    """Every citation the answer shows: of its points, its branches and its holding map."""
    cited = [c for p in answer.points for c in p.citations]
    cited += [c for m in answer.missing_info for c in m.citations]
    cited += [c for d in answer.differences for c in d.citations]
    cited += [r.citation for r in answer.holding_map.rows] + answer.holding_map.citations
    unreviewed = sum(c.review_status == "analyzed" for c in cited)
    return GateCited(approved=len(cited) - unreviewed, unreviewed=unreviewed)


@dataclass
class GateResult:
    answer: Answer | None
    issues: list[str]
    drops: GateDrops = field(default_factory=GateDrops)
    # Fixed codes only: detailed issues belong in model feedback, never in logs.
    issue_counts: dict[str, int] = field(default_factory=dict)
    # The required sources the answer does not cite (task 26d); on a passing answer only.
    uncited: list[str] = field(default_factory=list)
    # A draft refused for a soft issue alone (`SOFT_ISSUES`) still makes this answer: the one kept
    # if the corrected draft fails, so that a correction asked for cannot cost the answer.
    kept: Answer | None = None


# The issues a draft is corrected for once and that never cost the answer.
SOFT_ISSUES = frozenset({"uncited_required", "statute_cross_reference", "too_many_branches"})
# The branches ("şu durumda değişir") an answer may have (task 29b-2).
MAX_BRANCHES = MAX_MISSING_INFO

# The statute's own cross-reference wording copied into the answer (task 154b; review round 1):
# "17. maddenin II numaralı bendi", "(a) bendi dışında", "(a) bendi uyarınca". The answer names
# the institution in the lawyer's term (`terms.yaml`) and cites the article; a quote keeps the
# statute's words. A precise citation in the text ("4 üncü maddesinin birinci fıkrasının (a) bendi
# kapsamındaki") is no copy and is not looked for. Matched in `alias_form` (Turkish case folding,
# single spaces).
_CROSS_REFERENCE = re.compile(
    r"numaralı (?:alt )?bend\w*(?: \w+)?"
    r"|(?:\( ?[a-zçğıöşü]{1,2} ?\) )?(?:alt )?(?<!\w)bend\w* (?:uyarınca|gereğince|dışında\w*)"
)
# What the answer quotes between quotation marks is the source's words, not its own: double,
# single and Turkish quotes. A single quote opens after no letter and closes before none, so the
# apostrophe of a suffix ("m.24'te", "m.24’te") is no quote.
_QUOTED = re.compile(r'"[^"]*"|“[^”]*”|«[^»]*»|(?<!\w)‘.*?’(?!\w)|(?<!\w)\'.*?\'(?!\w)')


def usul_rule(asked_aspects: Sequence[str]) -> bool:
    """The condition/procedure rule (task 26d) holds: the conditions are asked, the procedure
    is not."""
    return "kosul" in asked_aspects and "usul" not in asked_aspects


def _quote_key(text: str) -> str:
    return " ".join(text.casefold().split())


def _rests_on(cited: CitationRef, row: HoldingRow) -> bool:
    """`cited` quotes the row's words: the same source, one quote inside the other."""
    if cited.source_id != row.citation.source_id or not cited.quote:
        return False
    a, b = _quote_key(cited.quote), _quote_key(row.condition_quote)
    return a in b or b in a


def usul_only(citations: Sequence[CitationRef], rows: Sequence[HoldingRow]) -> bool:
    """Every citation quotes a `usul` row and no row of another aspect: the item says nothing but
    the procedure. A citation that quotes no row is not of the procedure."""
    if not citations:
        return False
    for cited in citations:
        on = [r for r in rows if _rests_on(cited, r)]
        if not on or any(r.aspect != "usul" for r in on):
            return False
    return True


def cite_sets(must_cite: Sequence[str], groups: Mapping[str, str]) -> list[list[str]]:
    """`must_cite` as what must be cited: each künye alone, the künyes of a group (`groups`: künye
    to group, task 26e) together, one of them being enough; in the order of `must_cite`."""
    sets: dict[str, list[str]] = {}
    for ref in must_cite:
        sets.setdefault(groups.get(ref) or f"ref:{ref}", []).append(ref)
    return list(sets.values())


def cite_list(must_cite: Sequence[str], groups: Mapping[str, str]) -> str:
    """`must_cite` as the models read it: a group's künyes joined by "veya"."""
    return ", ".join(" veya ".join(refs) for refs in cite_sets(must_cite, groups))


def uncited_required(
    must_cite: Sequence[str],
    citations: Iterable[CitationRef],
    groups: Mapping[str, str] | None = None,
) -> list[str]:
    """The künyes of `must_cite` that no citation is of (or of a part of); of a group, all its
    künyes when none of them is cited."""
    cited = [c.ref for c in citations]
    uncited: list[str] = []
    for refs in cite_sets(must_cite, groups or {}):
        if not any(covers(c, ref) for c in cited for ref in refs):
            uncited += refs
    return uncited


def cross_references(draft: DraftOutput) -> list[str]:
    """The statute cross-reference wordings (`_CROSS_REFERENCE`) in the answer's own text: the
    headline, the points and the branches (task 154b); never a quote, a citation or what the
    text puts between quotation marks. Each wording once, in order."""
    texts = [draft.headline, *(p.text for p in draft.points), *(d.text for d in draft.differences)]
    texts += [t for m in draft.missing_info for t in (m.condition, m.result)]
    found = (
        m.group(0)
        for text in texts
        for m in _CROSS_REFERENCE.finditer(alias_form(_QUOTED.sub(" ", text)))
    )
    return list(dict.fromkeys(found))


def holding_issue(rows: Sequence[HoldingRow]) -> tuple[str, str] | None:
    """No row or explicit inapplicability cannot support an ordinary rights answer.

    not_met is different: the rule applies, but its condition is not satisfied.
    Mixed and unknown rows remain eligible for the normal draft gate.
    """
    if not rows:
        return "no_verified_rows", "doğrulanan hüküm haritası satırı yoktur"
    if all(r.result == "not_applicable" for r in rows):
        return (
            "all_holdings_not_applicable",
            "doğrulanan hükümlerin tamamı uygulanamaz olarak işaretlenmiştir; "
            "bu kaynaklarla soruya cevap verilemez",
        )
    return None


def draft_texts(draft: DraftOutput) -> list[str]:
    """Every sentence the model wrote in the draft (the quotes are the sources' own words)."""
    texts = [draft.headline, draft.reasoning_summary]
    texts += [p.text for p in draft.points]
    texts += [t for m in draft.missing_info for t in (m.condition, m.result)]
    texts += [d.text for d in draft.differences]
    texts += [
        c.used_for
        for picks in [
            *[p.citations for p in draft.points],
            *[d.citations for d in draft.differences],
            *[m.citations for m in draft.missing_info],
        ]
        for c in picks
        if c.used_for
    ]
    return texts


def _context_texts(rows: Sequence[HoldingRow], facts: CaseFacts | None) -> list[str]:
    """The words the models wrote outside the draft: into the rows and the title of the facts
    (a row's quote is the source's own words and is not scanned)."""
    texts = [t for r in rows for t in (r.condition, r.fact_value) if t]
    if facts is not None:
        texts.append(facts.title)
    return texts


def progressive_in(
    draft: DraftOutput, rows: Sequence[HoldingRow] = (), facts: CaseFacts | None = None
) -> list[str]:
    """The "-iyor" forms in the draft and in the words the models wrote into the rows and the
    title of the facts."""
    return progressive_forms(draft_texts(draft) + _context_texts(rows, facts))


def _sentences(text: str) -> list[str]:
    """The sentences of `text`; "4857 s. Kanun m. 18" or "2. fıkra" is not cut."""
    sentences, start = [], 0
    for end in _SENTENCE_END.finditer(text):
        before = text[start : end.start()].split()
        word = before[-1].strip("()[]\"'«»").lower() if before else ""
        if end.group().startswith(".") and (word in _ABBREVIATIONS or word.isdigit()):
            continue
        sentences.append(text[start : end.end()])
        start = end.end()
    sentences.append(text[start:])
    return [" ".join(s.split()) for s in sentences if s.strip()]


def progressive_sentences(texts: Iterable[str]) -> list[str]:
    """The sentences of `texts` with an "-iyor" form, each once: what a correction rewrites."""
    found = [s for t in texts for s in _sentences(t) if progressive_forms([s])]
    return list(dict.fromkeys(found))


def _formal(text: str, drops: GateDrops) -> str:
    """`text` without its sentences in the "-iyor" form; the others are kept as written."""
    sentences = _sentences(text)
    kept = [s for s in sentences if not progressive_forms([s])]
    drops.sentences += len(sentences) - len(kept)
    return text if len(kept) == len(sentences) else " ".join(kept)


def _register_feedback(forms: Sequence[str], sentences: Sequence[str]) -> str:
    return (
        f"-iyor kipi kullanılmıştır: {', '.join(forms)}. Şu cümleleri anlamlarını koruyarak "
        "-mektedir / -maktadır kipi veya geniş zamanla yeniden yaz: "
        + "; ".join(f"«{s}»" for s in sentences)
    )


def _headline_supported(
    draft: DraftOutput,
    rows: Sequence[HoldingRow],
    sources: dict[str, ReadSource],
    applied_on: date,
    numbers: Sequence[int],
) -> bool:
    """The headline names at least one row (`numbers`, of `draft.headline_rows`); every row it
    names is one of the holding map and stands on a source that was read and is in force on the
    date of the law applied; not all of them are inapplicable, and a definite headline names a row
    that is met or not met."""
    if not numbers or any(not 1 <= n <= len(rows) for n in numbers):
        return False
    named = [rows[n - 1] for n in numbers]
    if all(r.result == "not_applicable" for r in named):
        return False
    if draft.status == "definite" and not any(r.result in ("met", "not_met") for r in named):
        return False
    ids = {r.citation.source_id for r in named}
    return all(i in sources and valid_on(sources[i], applied_on) for i in ids)


def _informal(texts: Iterable[str | None]) -> bool:
    return bool(progressive_forms(t for t in texts if t))


def _with_unreviewed_note(answer: Answer) -> Answer:
    """Decision K1: the note of an answer whose every citation is to an unreviewed source."""
    counts = cited_by_status(answer)
    if counts.unreviewed and not counts.approved:
        answer.status_note += f" {ONLY_UNREVIEWED}"
    return answer


# This gate checks quote presence and provenance, not whether the claim follows from it.
# In particular, a genuine but irrelevant quote can still pass. Support and threshold
# fidelity are model instructions, with real-model/legal review still required.
def _cite(
    picks: list[CitationPick],
    sources: dict[str, ReadSource],
    applied_on: date,
    drops: GateDrops,
) -> list[CitationRef]:
    cited = []
    for pick in picks:
        # By its id, or by its künye when one source read has it (`named_source`).
        source = named_source(sources, pick.source_id)
        sub = pick.sub or kunye_sub(pick.source_id)
        quote = pick.quote.strip() if pick.quote else None
        if source is None or not valid_on(source, applied_on):
            drops.citations += 1
        elif not quote or locate(source, quote) is None:
            drops.citations += 1
        else:
            drops.subs += bool(sub) and checked_sub(source, sub, quote) is None
            cited.append(
                citation(
                    source,
                    sub=sub,
                    quote=quote or None,
                    used_for=pick.used_for,
                )
            )
    return cited


def _chips(
    topic: Topic,
    facts: CaseFacts,
    question_type: QuestionType,
    needed: Collection[str] | None = None,
    assumed: Collection[str] = (),
) -> list[FactChip]:
    """The facts the answer rests on: those given, and the critical ones still missing (of
    `needed`, those that change this answer: `facts.critical_unknown`). A `bilgi` question judges
    no case: only what the user gave (the scope) is shown. A fact an assumption closes (`assumed`,
    task 29b-2) is no unknown fact of the answer."""
    critical = (
        {k for k in critical_unknown(topic, facts, needed) if k not in assumed}
        if question_type == "olay"
        else set()
    )
    return [
        FactChip(fact_key=f.key, label=f.label, status=f.status)
        for f in facts.facts
        if f.status != "unknown" or f.key in critical
    ]


def _status_note(
    status: AnswerStatus, date_assumed: bool, unread: Sequence[str], assumed: bool = False
) -> str:
    """The note under the answer; with `assumed`, it says the answer rests on the assumptions it
    states (task 29b-2)."""
    if status == "definite":
        return (
            "Verdiğiniz bilgilere ve cevapta belirtilen varsayımlara göre."
            if assumed
            else "Verdiğiniz bilgilere göre."
        )
    note = GENERAL_NOTE if status == "general" else "Eksik bilgiler nedeniyle koşullu cevaptır."
    if assumed:
        note += " Cevapta belirtilen varsayımlar esas alınmıştır."
    if date_assumed:
        note += f" {DATE_ASSUMED_NOTE}"
    if unread:
        note += f" Okunamayan kaynaklar bulunmaktadır: {', '.join(unread)}."
    return note


def case_framed(headline: str) -> bool:
    """The headline frames a rule as a case (`_CASE_FRAME`), or says a result cannot be
    determined next to a fact, a case or information."""
    text = headline.replace("İ", "i").replace("I", "ı").lower()
    return bool(_CASE_FRAME.search(text)) or bool(
        _UNDETERMINED.search(text) and _CASE_WORD.search(text)
    )


def known_dates(
    question: str, facts: CaseFacts, read: Sequence[ReadSource], applied_on: date
) -> set[date]:
    """The dates an answer may repeat besides the computed ones: those of the question, the
    facts, the sources read and the date of the law applied."""
    texts = [question, *(f.value or "" for f in facts.facts)]
    texts += [p.text for s in read for p in s.passages]
    found = {d for t in texts for d in dates_in(t)}
    return found | {applied_on} | ({facts.event_date} if facts.event_date else set())


def known_amounts(question: str, facts: CaseFacts) -> set[Decimal]:
    """The TL amounts an answer may repeat besides the computed ones (task 29b-3): the user's own,
    those of the question and the facts. Never those of the sources read: an amount in a passage
    (an old ceiling) is not this case's, and the model writes only what the engine computed
    (md. 29)."""
    texts = [question, *(f.value or "" for f in facts.facts)]
    return {a for t in texts for a, _, _ in amounts_in(t)}


def calculations_of(
    topic: Topic, question_type: QuestionType, calc: CaseCalc | None
) -> list[Calculation]:
    """The answer's calculations: the case computed (task 154c) first, then what the template's
    calculations need. A general answer has none (md. 29)."""
    if question_type == "bilgi":
        return []
    computed = [calc.calculation] if calc is not None else []
    # The template's need of an amount the engine computed (or asked for) is that calculation.
    covered = {AMOUNT_TITLES[k] for k in calc.amount_kinds} if calc is not None else set()
    return computed + [
        Calculation(title=c.title, needs=c.needs)
        for c in topic.calculations
        if c.title not in covered
    ]


def _law_text(applied_on: date) -> str:
    return f"{applied_on.strftime('%d.%m.%Y')} tarihinde yürürlükte olan metin"


def _assumption(listed: Assumption) -> AnswerAssumption:
    """The assumption as the answer shows it: always the listed sentence. The draft's own wording
    is never shown, so it cannot carry a legal claim the list does not make."""
    line = " ".join(listed.value.split())[:ASSUMPTION_MAX_CHARS]
    return AnswerAssumption(key=listed.key, label=listed.label, text=line)


def _shown_assumptions(
    draft: DraftOutput, listed: Mapping[str, Assumption]
) -> list[AnswerAssumption]:
    """The listed assumptions the draft names, each once, in its order; a key the list has not is
    dropped (the draft invents no assumption)."""
    keys = dict.fromkeys(item.key for item in draft.assumptions if item.key in listed)
    return [_assumption(listed[k]) for k in keys]


def check_draft(
    draft: DraftOutput,
    *,
    topic: Topic,
    facts: CaseFacts,
    rows: list[HoldingRow],
    read: list[ReadSource],
    applied_on: date,
    date_assumed: bool,
    unread: Sequence[str] = (),
    final: bool = False,
    question_type: QuestionType = "olay",
    asked_aspects: Sequence[str] = (),
    must_cite: Sequence[str] = (),
    cite_groups: Mapping[str, str] | None = None,
    needed: Collection[str] | None = None,
    calc: CaseCalc | None = None,
    question: str = "",
    today: date | None = None,
    assumptions: Sequence[Assumption] = (),
    assumed_rows: Collection[tuple[str, str]] = (),
) -> GateResult:
    """The answer of `draft`, or why there is none. `final`: the draft is the last one, made after
    the gate asked for a correction. Its points and branches with a sentence in the "-iyor" form
    drop whole (a sentence of them alone may carry the qualification that gives the rest its
    meaning), and so do its branches whose key is no fact of the template; of its gerekçe only
    such sentences drop. An informal headline, or a draft left with no gerekçe, no point or not a
    branch for every unknown critical fact, is refused.

    A `bilgi` question (task 26b) is answered `general`: the rule, no case. Its branches are what
    varies with the case and are optional, no unknown fact must have one, and a headline that
    frames the rule as a case ("somut olayda", "bilinmediğinden") is refused. Everything of md. 25
    (no citation of a source not read, the quote check) is as for a case.

    `asked_aspects`: what the question asks (task 26d), for the condition/procedure rule;
    `must_cite`: the künyes the answer must cite (read, in their branch); `cite_groups`: those of
    them one of a group is enough of (künye to group, task 26e); `needed`: the facts the question
    analysis says change this answer (task 154a), the only unknown critical facts that need a
    branch (None: all of them). `calc`: the case computed by code (task 154c), whose numbers the
    answer may not contradict; `question` and `today` for that check. `assumptions`: the facts the
    case answer may take at their ordinary value (task 29b-2) and `assumed_rows`: the holding rows
    (`holding.assumed_unknown_rows`) that are unknown for such a fact alone."""
    general = question_type == "bilgi"
    listed = {} if general else {a.key: a for a in assumptions}
    sources = {s.source_id: s for s in read}
    drops = GateDrops()
    issues = []
    issue_counts: dict[str, int] = {}
    keys = [f.key for f in topic.facts]

    def reject(code: str, feedback: str, count: int = 1) -> None:
        issues.append(feedback)
        issue_counts[code] = count

    blocked = holding_issue(rows)
    if blocked:
        reject(*blocked)

    known = known_dates(question, facts, read, applied_on) if calc is not None else set()
    known_money = known_amounts(question, facts) if calc is not None else set()

    def wrong_in(text: str | None) -> list[str]:
        if calc is None or not text:
            return []
        return wrong_numbers(text, calc, known, today or applied_on, known_money)

    if calc is not None:
        # The last draft is checked by its headline here; its points, branches and gerekçe
        # sentences with a wrong number drop below.
        checked = [draft.headline] if final else draft_texts(draft)
        if wrong := list(dict.fromkeys(w for t in checked for w in wrong_in(t))):
            reject("calculation_mismatch", mismatch_feedback(wrong, calc), len(wrong))

    context = _context_texts(rows, facts)
    scanned = context if final else draft_texts(draft) + context
    if forms := progressive_forms(scanned):
        reject(
            "progressive_form",
            _register_feedback(forms, progressive_sentences(scanned)),
            len(forms),
        )
    reasoning = _formal(draft.reasoning_summary, drops) if final else draft.reasoning_summary
    if final and calc is not None:
        sentences = _sentences(reasoning)
        kept_sentences = [s for s in sentences if not wrong_in(s)]
        drops.sentences += len(sentences) - len(kept_sentences)
        if len(kept_sentences) != len(sentences):
            reasoning = " ".join(kept_sentences)
    if final and (_informal([draft.headline]) or not reasoning):
        lost = [draft.headline, *([] if reasoning else [draft.reasoning_summary])]
        reject(
            "progressive_form",
            "başlık -iyor kipindedir veya gerekçe yalnız -iyor kipindeki cümlelerden "
            "oluşmaktadır; bunlar düşünce cevap anlamını yitirmektedir",
            len(progressive_forms(lost)),
        )
    procedure = usul_rule(asked_aspects)
    usul_named = [
        n
        for n in draft.headline_rows
        if procedure and 1 <= n <= len(rows) and rows[n - 1].aspect == "usul"
    ]
    headline_rows = [n for n in draft.headline_rows if n not in usul_named]
    if usul_named and final:
        drops.usul += len(usul_named)
    elif usul_named:
        reject(
            "usul_headline",
            "soru hakkın koşullarını sormaktadır, usulünü sormamaktadır: usul satırı "
            f"({', '.join(str(n) for n in usul_named)}) başlığın dayanağı (headline_rows) "
            "olamaz; başlığı koşul satırlarına dayandır.",
            len(usul_named),
        )
    if not blocked and not _headline_supported(
        draft, rows, sources, applied_on, draft.headline_rows if not final else headline_rows
    ):
        # A final headline that falls only because it rested on usul rows is traced apart
        # (review of 26d), so a live run tells it from a headline with no basis at all.
        on_usul = (
            final
            and bool(usul_named)
            and _headline_supported(draft, rows, sources, applied_on, draft.headline_rows)
        )
        reject(
            "usul_headline_final" if on_usul else "unsupported_headline",
            "headline_rows, başlığın sonucunu dayandırdığı hüküm haritası satırlarının row "
            "numaralarını içermelidir; her numara verilen bir satıra karşılık gelmelidir, "
            "satırların tamamı uygulanamaz olamaz ve kesin cevapta en az biri met veya "
            "not_met olmalıdır. Hiçbir doğrulanan satıra dayanmayan başlık yazma.",
        )
    invented = list(
        dict.fromkeys(m.fact_key for m in draft.missing_info if m.fact_key not in (None, *keys))
    )
    if invented and not final:
        reject(
            "unknown_fact_key",
            f"missing_info içinde şablonda olmayan fact_key kullanılmıştır: "
            f"{', '.join(str(k) for k in invented)}. Yalnız şu anahtarlar kullanılabilir: "
            f"{', '.join(keys)}; uygun anahtar yoksa fact_key null bırakılmalıdır.",
            len(invented),
        )

    points = []
    usul_points = []
    for number, p in enumerate(draft.points, start=1):
        dropped = final and (
            _informal([p.text, *(c.used_for for c in p.citations)])
            or any(wrong_in(t) for t in [p.text, *(c.used_for for c in p.citations)])
        )
        cited = [] if dropped else _cite(p.citations, sources, applied_on, drops)
        if procedure and usul_only(cited, rows):
            if final:
                drops.usul += 1
                drops.points += 1
                continue
            usul_points.append(number)
        if cited:
            points.append(AnswerPoint(text=p.text, citations=cited))
        else:
            drops.points += 1
    if usul_points:
        reject(
            "usul_point",
            "soru hakkın koşullarını sormaktadır, usulünü sormamaktadır: şu noktalar yalnız usul "
            f"satırlarının alıntısına dayanmaktadır: {', '.join(map(str, usul_points))}. "
            "Usul adımını (istek, başvuru, bildirim, belge, onay, sevk, ilişik kesme) koşul gibi "
            "yazma; bu noktaları çıkar veya koşul satırlarının alıntısına dayandır.",
            len(usul_points),
        )
    if not points:
        reject("no_verified_points", "atıfı doğrulanan nokta kalmamıştır")

    def dropped_last(m: MissingDraft) -> bool:
        texts = [m.condition, m.result, *(c.used_for for c in m.citations)]
        return final and (_informal(texts) or m.fact_key in invented or any(map(wrong_in, texts)))

    missing_info = []
    given = {f.key for f in facts.facts if f.status != "unknown"}
    kept_branches = [m for m in draft.missing_info if not dropped_last(m)]
    on_given = [m for m in kept_branches if m.fact_key in given]
    # A conditional answer says what it depends on: its branches on given facts drop only while
    # another branch stays (else the draft is judged as written, as before task 154d).
    if not general and len(on_given) == len(kept_branches):
        on_given = []
    drops.known += len(on_given)
    for m in draft.missing_info:
        if m in on_given:
            continue
        if dropped_last(m):
            drops.branches += 1
            continue
        cited = _cite(m.citations, sources, applied_on, drops)
        if m.citations and len(cited) != len(m.citations):
            reject(
                "unsupported_branch",
                "koşullu dalın dayanak alıntısı doğrulanamamıştır; hukuki sonuç uydurma, "
                "okunan destek yoksa kaynak yetersizliğini belirt",
            )
        missing_info.append(
            MissingInfo(
                fact_key=m.fact_key,
                condition=m.condition,
                result=m.result,
                citations=cited,
            )
        )

    # At most two branches (task 29b-2), always: the draft is corrected once; then the first two
    # stay, those on a critical fact still to be answered first. A critical unknown fact beyond
    # the first two is no branch; it shows as one line ("netleşmesi gereken diğer bilgiler").
    critical = [] if general else critical_unknown(topic, facts, needed)
    required = set(critical[:MAX_BRANCHES])
    if len(missing_info) > MAX_BRANCHES:
        if final:
            drops.branches += len(missing_info) - MAX_BRANCHES
        else:
            reject(
                "too_many_branches",
                f"missing_info en çok {MAX_BRANCHES} dal olabilir ve yalnız sorulan yönün sonucunu "
                f"değiştirenleri söylemelidir; {len(missing_info)} dal yazılmıştır. En önemli "
                f"{MAX_BRANCHES} dalı bırak.",
                len(missing_info) - MAX_BRANCHES,
            )
        ranked = sorted(
            range(len(missing_info)), key=lambda i: (missing_info[i].fact_key not in required, i)
        )
        keep = set(ranked[:MAX_BRANCHES])
        missing_info = [m for i, m in enumerate(missing_info) if i in keep]
    labels = {tf.key: tf.label for tf in topic.facts}
    branch_keys = {m.fact_key for m in missing_info}
    further_unknowns = (
        []
        if draft.status != "conditional"
        else [labels[k] for k in critical if k not in branch_keys and k not in listed]
    )

    differences: list[AnswerPoint] = []
    if general:
        for d in draft.differences:
            texts = [d.text, *(c.used_for for c in d.citations)]
            cited = (
                [] if final and _informal(texts) else _cite(d.citations, sources, applied_on, drops)
            )
            if cited:
                differences.append(AnswerPoint(text=d.text, citations=cited))
            else:
                drops.points += 1

    shown_assumptions = _shown_assumptions(draft, listed)
    shown = {a.key for a in shown_assumptions}

    if general != (draft.status == "general"):
        reject(
            "status_type",
            'bilgi sorusunun cevabı status "general" ile yazılır'
            if general
            else 'olay sorusunun cevabı "general" olamaz; "definite" veya "conditional" yaz',
        )
    if general:
        if case_framed(draft.headline):
            reject(
                "case_framed_headline",
                "başlık kuralı olay gibi çerçevelemektedir (somut olay, bilinmeyen veya "
                "belirtilmeyen olgu, belirlenemeyen sonuç); bilgi sorusunda başlık kuralın "
                "kendisini söyler, olaya göre değişen haller missing_info içinde kalır",
            )
    elif draft.status == "definite":
        # A fact an assumption closes is no unknown fact (task 29b-2).
        if missing := [k for k in critical_unknown(topic, facts, needed) if k not in listed]:
            reject(
                "critical_unknown",
                f"kritik olgu bilinmezken kesin cevap verilemez: {', '.join(missing)}",
                len(missing),
            )
        # A certainty that rests on assumptions shows every one it rests on: the critical facts
        # they close and the facts an excused unknown row depends on (all of them, not one).
        resting = {k for k in critical_unknown(topic, facts, needed) if k in listed}
        for r in rows:
            if r.result == "unknown" and any(_same_row(_row_key(r), k) for k in assumed_rows):
                resting |= set(r.depends_on_facts) & set(listed)
        if absent := [k for k in listed if k in resting and k not in shown]:
            if final:
                shown_assumptions += [_assumption(listed[k]) for k in absent]
            else:
                reject(
                    "assumption_missing",
                    "kesin cevap varsayımlara dayanmaktadır: assumptions alanında dayandığın her "
                    f"varsayımı key (listedeki key) ile yaz; eksik: {', '.join(absent)}.",
                    len(absent),
                )
        if unread:
            reject(
                "unread_source",
                f"okunamayan kaynak varken kesin cevap verilemez: {', '.join(unread)}",
                len(unread),
            )
        # Only a row that is unknown for an assumed fact alone is excused (task 29b-2).
        if any(
            r.result == "unknown" and not any(_same_row(_row_key(r), k) for k in assumed_rows)
            for r in rows
        ):
            reject(
                "unknown_holding",
                "hüküm haritasında sonucu bilinmeyen satır varken kesin cevap verilemez",
            )
    else:
        if not missing_info:
            reject(
                "missing_conditions",
                "koşullu cevap neye bağlı olduğunu (missing_info) söylemelidir",
            )
        represented = {m.fact_key for m in missing_info}
        uncovered = [key for key in critical[:MAX_BRANCHES] if key not in represented]
        if uncovered:
            reject(
                "uncovered_critical_facts",
                "missing_info içinde her bilinmeyen kritik olgunun fact_key değeri bulunmalıdır; "
                f"eksik anahtarlar: {', '.join(uncovered)}. Okunan destek yoksa hukuki sonuç "
                "veya atıf uydurma; netleştirme iste veya kaynak yetersizliğini belirt.",
                len(uncovered),
            )
    cited_all = [c for p in points for c in p.citations] + [
        c for d in differences for c in d.citations
    ]
    uncited = uncited_required(
        must_cite, cited_all + [c for m in missing_info for c in m.citations], cite_groups
    )
    if uncited and not final:
        reject(
            "uncited_required",
            "şu kaynaklar okunmuştur ve cevapta atıf yapılması zorunludur: "
            f"{cite_list(uncited, cite_groups or {})}. Bu kaynağın soruya ilişkin hükmünü bir "
            "noktada veya dalda kaynaktan birebir alıntıyla göster.",
            len(cite_sets(uncited, cite_groups or {})),
        )
    if (wording := cross_references(draft)) and not final:
        reject(
            "statute_cross_reference",
            "cevap metni kanunun göndermesini kopyalamaktadır: "
            f"{'; '.join(wording)}. Kurumu hukukçunun terimiyle adlandır (talimattaki terim "
            "listesi), maddeyi atıfla göster; alıntılar (quote) kaynaktan birebir kalır.",
            len(wording),
        )
    if issues and not set(issue_counts) <= SOFT_ISSUES:
        return GateResult(None, issues, drops, issue_counts)

    try:
        answer = Answer(
            status=draft.status,
            question_type=question_type,
            status_note=_status_note(draft.status, date_assumed, unread, bool(shown_assumptions)),
            headline=draft.headline,
            fact_chips=_chips(topic, facts, question_type, needed, set(listed)),
            points=points,
            short_point_count=min(3, len(points)),
            missing_info=missing_info,
            further_unknowns=further_unknowns,
            assumptions=shown_assumptions,
            differences=differences,
            # A general answer judges no case: no map is shown (task 29b-2); the rows above still
            # decided whether its headline stands.
            holding_map=HoldingMap(rows=[] if general else rows, reasoning_summary=reasoning),
            calculations=calculations_of(topic, question_type, calc),
            read_sources=summarize(read),
            applied_law_date=applied_on,
            applied_law_text=_law_text(applied_on),
        )
    except ValidationError as exc:
        return GateResult(
            None,
            [f"şema: {e['msg']}" for e in exc.errors()],
            drops,
            {"answer_schema": exc.error_count()},
        )
    if issues:
        # Refused for a soft issue alone: corrected once, this answer is kept in case it fails.
        return GateResult(
            None, issues, drops, issue_counts, uncited, kept=_with_unreviewed_note(answer)
        )
    return GateResult(_with_unreviewed_note(answer), [], drops, uncited=uncited)


def not_answered(
    *,
    topic: Topic,
    facts: CaseFacts,
    rows: list[HoldingRow],
    read: list[ReadSource],
    applied_on: date,
    date_assumed: bool,
    gap: SourceGap,
    unread: Sequence[str] = (),
    question_type: QuestionType = "olay",
    needed: Collection[str] | None = None,
    calc: CaseCalc | None = None,
) -> Answer:
    """The "kaynak yetersiz" answer (md. 25), given when no draft could pass the gate: it says so,
    shows the holding map rows that were verified, if any, and what was missing (`gap`). For a
    `bilgi` question it names no missing fact of a case and shows only the scope the user gave."""
    rows = [r for r in rows if not progressive_forms([r.condition, r.fact_value or ""])]
    shown_rows = (
        "Hüküm haritası yalnız doğrulanan hükümleri göstermektedir."
        if rows
        else "Doğrulanan hüküm bulunmamaktadır."
    )
    note = _status_note("conditional", date_assumed, unread)
    first = "Eksik bilgiler nedeniyle koşullu cevaptır."
    if not rows:
        note = note.replace(first, "Okunan kaynaklarda doğrulanabilen hüküm bulunamamıştır.")
    elif all(r.result == "not_applicable" for r in rows):
        note = note.replace(
            first, "Doğrulanan hükümler bu soruya uygulanabilir bir cevap için yeterli değildir."
        )
    elif question_type == "bilgi":
        note = note.replace(
            first, "Okunan kaynaklarla doğrulanmış bir genel kural açıklaması yazılamamıştır."
        )
    missing = (
        "Bu soru için gereken kaynaklar okunamamıştır."
        if gap.missing_sources
        else "Okunan kaynaklar bir cevap için yeterli bulunmamıştır."
    )
    answer = Answer(
        status="conditional",
        question_type=question_type,
        status_note=note,
        headline=NOT_ANSWERED,
        fact_chips=_chips(topic, facts, question_type, needed),
        points=[
            AnswerPoint(
                text=f"{missing} {shown_rows}",
                citations=[],
            )
        ],
        short_point_count=1,
        holding_map=HoldingMap(
            rows=rows,
            reasoning_summary="Cevap, kaynak doğrulama kapısından geçemediği için üretilmemiştir.",
        ),
        # The case computed by code from verified rows still stands (task 154c).
        calculations=[calc.calculation] if calc is not None and question_type == "olay" else [],
        read_sources=summarize(read),
        applied_law_date=applied_on,
        applied_law_text=_law_text(applied_on),
        source_gap=gap,
    )
    return _with_unreviewed_note(answer)
