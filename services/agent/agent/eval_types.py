"""The question type eval (task 26a, classifier of task 26b).

    python -m agent.eval_types [--file PATH] [--llm] [--json PATH]
    python -m agent.eval_types --asks [--file PATH] [--cases DIR] [--llm] [--json PATH]

Runs a classifier over the labelled set `eval/question_types.yaml` and prints the confusion table
of the type (`bilgi` | `olay`), the accuracy, the errors by direction (`olay→bilgi` is the costly
one: a case would get no clarification), the score of the majority class (a classifier that always
answers the larger type, the floor raw accuracy must beat), the domain accuracy and the share of
questions the code layer decided.

A classifier is a function `question -> Classified(type, domain, layer)`: `type` and `domain` may
be None (no decision), `layer` names who decided (`code_*` for a code layer, `model`, `default`
for the fallback no layer decided). Without `--llm` the classifier is the code layer of
`agent.classify` alone (no model is called; a question it does not decide has no type). With
`--llm` the real intake model reads each question once (the models of `LlmSettings`; it costs
money) and `agent.classify` decides as in the graph: the code signals first, then the model's
label; the field is the template's, for the general one the statutes named, else the model's.
The code layer gives a field only where the question names a statute, so its domain accuracy is
low by design: the domain acceptance (≥ 85%) is measured with `--llm` only.

`--asks` (task 154a) runs the intake's decision alone (`agent.nodes.decide_intake`: the intake
call, the facts, the type, the thread relation, the needed-facts filter and the ask guard; no
knowledge base, no map, no draft) over the questions of `eval/question_types.yaml` or the turns
of `eval/question_first.yaml` (each conversation's turns in order, each fed the thread the graph
would carry, a clarification skipped), and reports per turn the type, who decided it, the topic,
the scope, the relation and the fact keys asked; in total the type accuracy, the `asks: none`
turns that asked something, the `must_not_ask` violations and the `bilgi`-labelled turns that
asked something. With `--llm` the models of the settings read every turn (it costs money);
without it a fake stands in for the model (`LabelIntake`): its analysis is made from the labels,
not read from the question (the topic the case names, the scope of the type label, relation
`yeni` on every later turn, `needed_facts: []` on an `asks: none` turn, no fact). It measures the
code path, not a model: an `asks: none` turn asks nothing partly because the fake says nothing is
needed, and a fact-only `devam` turn is `devam` only by the code guard.

A `case:` turn of a question-first set reads `<id>.yaml` from the folder `--cases DIR`; without
it, from `cases/` next to the `--file` YAML, else from the repository's `eval/cases/` (when it
exists). In the agent container, copy the case files next to the YAML or pass `--cases`.
"""

import argparse
import asyncio
import json
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple, cast, get_args

import yaml

from agent import prompts
from agent.classify import classify, code_signal, statute_numbers
from agent.facts import today_tr
from agent.llm import Llm, Models, Tier, pool_from_env
from agent.llm_schemas import AskGuardOutput, IntakeOutput
from agent.settings import LlmSettings
from agent.topics import GENERAL, get_topic, load_topics
from hukuk_models.chat import QuestionType
from hukuk_models.law_domain import LawDomain, statutes_domain

TYPES: tuple[str, ...] = get_args(QuestionType)
DOMAINS: tuple[str, ...] = get_args(LawDomain)
DEFAULT_FILE = Path(__file__).parents[3] / "eval" / "question_types.yaml"
# Where a `case:` turn's case is looked up after `cases/` next to the file (absent in a container).
DEFAULT_CASES = DEFAULT_FILE.parent / "cases"
# The layer of a decision made by code; "default" is the fallback nobody decided.
CODE_LAYER = "code"
DEFAULT_LAYER = "default"
SOURCE = re.compile(r"report|new|(case|bank|paraphrase|counter):\S+")
NONE = "-"


class Classified(NamedTuple):
    type: QuestionType | None
    domain: LawDomain | None
    layer: str


Classifier = Callable[[str], Classified]


@dataclass(frozen=True)
class Labelled:
    id: str
    question: str
    type: QuestionType
    domain: LawDomain
    source: str
    case: str | None = None
    note: str | None = None


def load_questions(path: Path = DEFAULT_FILE) -> list[Labelled]:
    """The labelled set, checked: unique ids and questions, known labels and sources, and a
    `paraphrase:` or `counter:` source that names a question of the set."""
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or not isinstance(loaded.get("questions"), list):
        raise ValueError(f"{path.name}: a `questions` list")
    questions = []
    for item in loaded["questions"]:
        unknown = set(item) - {f for f in Labelled.__dataclass_fields__}
        if unknown:
            raise ValueError(f"{item.get('id')}: unknown fields {sorted(unknown)}")
        q = Labelled(**item)
        if not q.question.strip():
            raise ValueError(f"{q.id}: empty question")
        if q.type not in TYPES:
            raise ValueError(f"{q.id}: type {q.type!r} is not one of {TYPES}")
        if q.domain not in DOMAINS:
            raise ValueError(f"{q.id}: domain {q.domain!r} is not one of {DOMAINS}")
        if SOURCE.fullmatch(q.source) is None:
            raise ValueError(f"{q.id}: source {q.source!r}")
        questions.append(q)
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("ids must be unique")
    texts = [" ".join(q.question.split()) for q in questions]
    if len(texts) != len(set(texts)):
        raise ValueError("a question is labelled twice")
    for q in questions:
        kind, _, target = q.source.partition(":")
        if kind in ("paraphrase", "counter") and target not in ids:
            raise ValueError(f"{q.id}: {q.source} names no question of the set")
    return questions


def code_layer(question: str) -> Classified:
    """The code layer of `agent.classify` alone: the type of a case or rule signal (no type where
    there is none), the field of the statutes the question names (none where it names none)."""
    signal = code_signal(question)
    domain = statutes_domain(statute_numbers(question))
    if signal.question_type is None:
        return Classified(None, domain, DEFAULT_LAYER)
    layer = "case" if signal.question_type == "olay" else "rule"
    return Classified(signal.question_type, domain, f"{CODE_LAYER}_{layer}")


# Questions the intake model reads at once in `--llm`.
LLM_CONCURRENCY = 3


async def model_layer(questions: Sequence[str], llm: Llm) -> dict[str, Classified]:
    """Each question through the intake model and `agent.classify`, as the graph's intake does
    for the first message of a thread."""
    topics = load_topics()
    gate = asyncio.Semaphore(LLM_CONCURRENCY)

    async def one(question: str) -> Classified:
        async with gate:
            out = await llm.run(
                "fast",
                IntakeOutput,
                prompts.INTAKE_INSTRUCTIONS,
                prompts.intake_prompt(question, topics, None, today=today_tr()),
            )
        topic = get_topic(out.topic)
        kind = classify(
            question,
            model_type=out.question_type,
            model_domain=out.domain,
            topic=topic,
            earlier=None,
            earlier_topic=None,
            earlier_type=None,
            general=topic.id == GENERAL,
        )
        return Classified(kind.question_type, kind.domain, kind.decided_by)

    found = await asyncio.gather(*(one(q) for q in questions))
    return dict(zip(questions, found, strict=True))


def live_llm() -> Llm:
    settings = LlmSettings()
    return Llm(
        Models(settings.agent_model_fast, settings.agent_model_strong), pool_from_env(settings)
    )


@dataclass
class Report:
    total: int = 0
    # confusion[expected][predicted]; predicted "-" when the classifier gave no type.
    confusion: dict[str, dict[str, int]] = field(default_factory=dict)
    correct: int = 0
    # Ids by direction: "olay→bilgi", "bilgi→olay", and "olay→-", "bilgi→-" without a type.
    errors: dict[str, list[str]] = field(default_factory=dict)
    domain_correct: int = 0
    domain_given: int = 0
    by_domain: dict[str, dict[str, int]] = field(default_factory=dict)
    layers: dict[str, int] = field(default_factory=dict)
    code_decided: int = 0
    code_correct: int = 0
    code_olay_to_bilgi: int = 0
    # The larger type of the set: what a classifier that always answers it gets right.
    majority: str = NONE
    majority_correct: int = 0

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.total if self.total else None

    @property
    def code_share(self) -> float | None:
        return self.code_decided / self.total if self.total else None

    @property
    def code_accuracy(self) -> float | None:
        return self.code_correct / self.code_decided if self.code_decided else None

    @property
    def majority_accuracy(self) -> float | None:
        return self.majority_correct / self.total if self.total else None

    @property
    def domain_accuracy(self) -> float | None:
        return self.domain_correct / self.total if self.total else None

    def as_json(self) -> dict[str, Any]:
        return asdict(self) | {
            "accuracy": self.accuracy,
            "code_share": self.code_share,
            "code_accuracy": self.code_accuracy,
            "domain_accuracy": self.domain_accuracy,
            "majority_accuracy": self.majority_accuracy,
        }


def evaluate(questions: Sequence[Labelled], classifier: Classifier) -> Report:
    report = Report(
        confusion={t: dict.fromkeys((*TYPES, NONE), 0) for t in TYPES},
        # The costly direction first: a case taken for a rule question gets no clarification.
        errors={d: [] for d in ("olay→bilgi", "bilgi→olay", f"olay→{NONE}", f"bilgi→{NONE}")},
        by_domain={d: {"total": 0, "correct": 0} for d in DOMAINS},
    )
    for q in questions:
        got = classifier(q.question)
        predicted = got.type or NONE
        report.total += 1
        report.confusion[q.type][predicted] += 1
        report.layers[got.layer] = report.layers.get(got.layer, 0) + 1
        if predicted == q.type:
            report.correct += 1
        else:
            report.errors[f"{q.type}→{predicted}"].append(q.id)
        if got.layer.startswith(CODE_LAYER) and got.type is not None:
            report.code_decided += 1
            report.code_correct += predicted == q.type
            report.code_olay_to_bilgi += q.type == "olay" and predicted == "bilgi"
        report.by_domain[q.domain]["total"] += 1
        if got.domain is not None:
            report.domain_given += 1
            if got.domain == q.domain:
                report.domain_correct += 1
                report.by_domain[q.domain]["correct"] += 1
    by_type = {t: report.confusion[t] for t in TYPES}
    if report.total:
        report.majority = max(TYPES, key=lambda t: sum(by_type[t].values()))
        report.majority_correct = sum(by_type[report.majority].values())
    return report


def _percent(value: float | None) -> str:
    return NONE if value is None else f"%{value * 100:.1f}"


def counts(questions: Sequence[Labelled]) -> list[str]:
    """The set by type × domain, as a markdown table."""
    lines = ["| tür | " + " | ".join(DOMAINS) + " | toplam |", "|---" * (len(DOMAINS) + 2) + "|"]
    for t in TYPES:
        row = [sum(q.type == t and q.domain == d for q in questions) for d in DOMAINS]
        lines.append(f"| {t} | " + " | ".join(map(str, row)) + f" | {sum(row)} |")
    row = [sum(q.domain == d for q in questions) for d in DOMAINS]
    lines.append("| toplam | " + " | ".join(map(str, row)) + f" | {len(questions)} |")
    return lines


# Why the code layer's domain accuracy says little (review of task 26b).
CODE_DOMAIN_NOTE = (
    "Kod katmanı alanı yalnız soruda geçen kanun numarasından verir (şablonun alanı ve modelin "
    "etiketi yoktur); bu oran alan kabulünü (≥ %85) ölçmez, alan kabulü yalnız --llm ile ölçülür."
)


def render(report: Report, name: str, *, code_only: bool = False) -> str:
    lines = [f"Sınıflayıcı: {name}, {report.total} soru", ""]
    lines += ["| beklenen \\ tahmin | " + " | ".join((*TYPES, NONE)) + " |", "|---|---|---|---|"]
    for t in TYPES:
        cells = " | ".join(str(report.confusion[t][p]) for p in (*TYPES, NONE))
        lines.append(f"| {t} | {cells} |")
    lines.append("")
    lines.append(f"- Tür doğruluğu: {_percent(report.accuracy)} ({report.correct}/{report.total})")
    for direction, ids in report.errors.items():
        if ids or NONE not in direction:
            lines.append(
                f"- Hata {direction}: {len(ids)}" + (f" ({', '.join(ids)})" if ids else "")
            )
    if report.majority != NONE:
        other = next(t for t in TYPES if t != report.majority)
        lines.append(
            f"- Çoğunluk sınıfı (hep {report.majority}): {_percent(report.majority_accuracy)} "
            f"({report.majority_correct}/{report.total}); hata {other}→{report.majority} "
            f"{report.total - report.majority_correct}, {report.majority}→{other} 0. Ham doğruluk "
            "bununla kıyaslanır; asıl ölçü olay→bilgi hatasıdır."
        )
    lines.append(
        f"- Kod katmanının karar verdiği: {_percent(report.code_share)} "
        f"({report.code_decided}/{report.total}); bunlarda doğruluk "
        f"{_percent(report.code_accuracy)}, olay→bilgi {report.code_olay_to_bilgi}"
    )
    layers = ", ".join(f"{k} {v}" for k, v in sorted(report.layers.items()))
    lines.append(f"- Katmanlar: {layers}")
    if report.domain_given:
        per = ", ".join(f"{d} {v['correct']}/{v['total']}" for d, v in report.by_domain.items())
        lines.append(
            f"- Alan doğruluğu: {_percent(report.domain_accuracy)} "
            f"({report.domain_correct}/{report.total}; {per})"
            + (f". {CODE_DOMAIN_NOTE}" if code_only else "")
        )
    else:
        lines.append(f"- Alan doğruluğu: {NONE} (sınıflayıcı alan vermiyor)")
    return "\n".join(lines)


@dataclass(frozen=True)
class AskTurn:
    """A turn whose intake decision `--asks` measures, with its labels: `asks` is None where the
    set gives none (`question_types.yaml`); `topic` the template the case names, if any."""

    id: str
    turn: int
    question: str
    type: QuestionType
    asks: str | None = None
    must_not_ask: tuple[str, ...] = ()
    topic: str | None = None


def _case_turn(cases_dirs: Sequence[Path], case_id: str) -> tuple[str, dict[str, Any]]:
    """The question and the expectations of the case `case_id`, from the first of `cases_dirs`
    that has it."""
    path = next(
        (d / f"{case_id}.yaml" for d in cases_dirs if (d / f"{case_id}.yaml").is_file()), None
    )
    if path is None:
        looked = ", ".join(str(d) for d in cases_dirs)
        raise ValueError(f"{case_id}: a case turn needs {case_id}.yaml in {looked} (--cases DIR)")
    case = yaml.safe_load(path.read_text(encoding="utf-8"))
    return case["question"], case.get("expected") or {}


# A case's `expected.asks` as a turn's.
_CASE_ASKS = {"none": "none", "some": "any"}


def load_turns(path: Path, cases_dir: Path | None = None) -> list[list[AskTurn]]:
    """The conversations of `path`: each question of a labelled set (`questions`) alone, or the
    turns of each case of a question-first set (`cases`). Only what the intake decision is
    measured on is read (question, type, asks, must_not_ask, the case's topic); the answer's
    expectations are `eval/score.py`'s. A `case:` turn's case comes from `cases_dir`; None: from
    `cases/` next to `path`, else `DEFAULT_CASES`."""
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(loaded, dict) and "questions" in loaded:
        return [[AskTurn(q.id, 1, q.question, q.type)] for q in load_questions(path)]
    if not isinstance(loaded, dict) or not isinstance(loaded.get("cases"), list):
        raise ValueError(f"{path.name}: a `questions` or a `cases` list")
    cases_dirs = [cases_dir] if cases_dir is not None else [path.parent / "cases", DEFAULT_CASES]
    conversations = []
    for case in loaded["cases"]:
        turns = []
        for number, turn in enumerate(case["turns"], start=1):
            question, expected = turn.get("question"), cast(dict[str, Any], {})
            if "case" in turn:
                question, expected = _case_turn(cases_dirs, turn["case"])
            kind = turn.get("type", expected.get("question_type"))
            if not isinstance(question, str) or kind not in TYPES:
                raise ValueError(f"{case['id']} turn {number}: a question and a type")
            turns.append(
                AskTurn(
                    id=case["id"],
                    turn=number,
                    question=question,
                    type=kind,
                    asks=turn.get("asks", _CASE_ASKS.get(expected.get("asks", ""))),
                    must_not_ask=tuple(turn.get("must_not_ask", [])),
                    topic=expected.get("topic"),
                )
            )
        conversations.append(turns)
    return conversations


class LabelIntake(Llm):
    """The offline fake of the intake model (no `--llm`): for each turn the analysis its labels
    imply (`analysis`), with no fact read from the question; the ask guard finds nothing stated.
    It measures the code path of the intake decision, not a model. Its relation is `yeni` on
    every later turn (a fact-only turn is `devam` only by the code guard) and its `needed_facts`
    is `[]` on an `asks: none` turn, so "asks nothing" there partly follows from the fake."""

    def __init__(self) -> None:
        super().__init__(Models("label", "label"))
        self.next: IntakeOutput | None = None

    @staticmethod
    def analysis(turn: AskTurn) -> IntakeOutput:
        """The template the case names (else the general one), the scope of the type label, a
        new question after the first turn, no fact needed where the turn asks nothing."""
        return IntakeOutput(
            topic=turn.topic or "genel",
            title=turn.id,
            scope="genel" if turn.type == "bilgi" else "somut",
            relation="yeni" if turn.turn > 1 else None,
            facts=[],
            needed_facts=[] if turn.asks == "none" else None,
        )

    async def run[T](self, tier: Tier, output_type: type[T], instructions: str, prompt: str) -> T:
        if output_type is IntakeOutput and self.next is not None:
            return cast(T, self.next)
        if output_type is AskGuardOutput:
            return cast(T, AskGuardOutput(answers=[]))
        raise TypeError(f"LabelIntake answers no {output_type.__name__}")


@dataclass
class AskedRow:
    id: str
    turn: int
    expected: str
    type: str
    decided_by: str
    topic: str
    scope: str
    relation: str
    asked: list[str]
    asks: str | None
    must_not_ask_violated: list[str]


async def asks_layer(
    conversations: Sequence[Sequence[AskTurn]], llm: Llm, today: date
) -> list[AskedRow]:
    """Each conversation's turns through `agent.nodes.decide_intake`, in order, each fed the
    thread the graph would carry after it (a clarification skipped leaves the facts as they
    are). With `LabelIntake` one at a time; with a real model `LLM_CONCURRENCY` conversations at
    once."""
    from agent.nodes import Thread, decide_intake

    gate = asyncio.Semaphore(1 if isinstance(llm, LabelIntake) else LLM_CONCURRENCY)

    async def one(turns: Sequence[AskTurn]) -> list[AskedRow]:
        rows = []
        thread = Thread()
        async with gate:
            for turn in turns:
                if isinstance(llm, LabelIntake):
                    llm.next = LabelIntake.analysis(turn)
                made = await decide_intake(llm, turn.question, thread, today)
                rows.append(
                    AskedRow(
                        id=turn.id,
                        turn=turn.turn,
                        expected=turn.type,
                        type=made.kind.question_type,
                        decided_by=made.kind.decided_by,
                        topic=made.topic.id,
                        scope=made.out.scope,
                        relation=(
                            f"{made.relation} ({made.relation_by})" if made.relation else NONE
                        ),
                        asked=list(made.asked),
                        asks=turn.asks,
                        must_not_ask_violated=[k for k in turn.must_not_ask if k in made.asked],
                    )
                )
                thread = Thread(
                    facts=made.facts,
                    topic=made.topic.id,
                    question_type=made.kind.question_type,
                    question=made.asked_question,
                    search_queries=made.search_queries,
                    needed_facts=made.needed,
                )
        return rows

    found = await asyncio.gather(*(one(c) for c in conversations))
    return [r for rows in found for r in rows]


def asks_totals(rows: Sequence[AskedRow]) -> dict[str, Any]:
    none_turns = [r for r in rows if r.asks == "none"]
    bilgi = [r for r in rows if r.expected == "bilgi"]
    return {
        "turns": len(rows),
        "type_correct": sum(r.type == r.expected for r in rows),
        "type_accuracy": sum(r.type == r.expected for r in rows) / len(rows) if rows else None,
        "asks_none_turns": len(none_turns),
        "asks_none_asked": [f"{r.id}/{r.turn}" for r in none_turns if r.asked],
        "must_not_ask_violations": [
            f"{r.id}/{r.turn}: {', '.join(r.must_not_ask_violated)}"
            for r in rows
            if r.must_not_ask_violated
        ],
        "bilgi_turns": len(bilgi),
        "bilgi_asked": [f"{r.id}/{r.turn}" for r in bilgi if r.asked],
    }


def render_asks(rows: Sequence[AskedRow], name: str) -> str:
    lines = [
        f"Giriş kararı: {name}, {len(rows)} tur",
        "",
        "| vaka | tur | beklenen | tür | karar | konu | kapsam | ilişki | sorulan |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        mark = "" if r.type == r.expected else " ✗"
        lines.append(
            f"| {r.id} | {r.turn} | {r.expected} | {r.type}{mark} | {r.decided_by} | {r.topic} "
            f"| {r.scope} | {r.relation} | {', '.join(r.asked) or NONE} |"
        )
    totals = asks_totals(rows)

    def listed(items: list[str]) -> str:
        return f"{len(items)}" + (f" ({'; '.join(items)})" if items else "")

    lines += [
        "",
        f"- Tür doğruluğu: {_percent(totals['type_accuracy'])} "
        f"({totals['type_correct']}/{totals['turns']})",
        f"- `asks: none` turunda soru soran: {listed(totals['asks_none_asked'])} / "
        f"{totals['asks_none_turns']} tur",
        f"- `must_not_ask` ihlali: {listed(totals['must_not_ask_violations'])}",
        f"- `bilgi` etiketli turda soru soran: {listed(totals['bilgi_asked'])} / "
        f"{totals['bilgi_turns']} tur",
    ]
    return "\n".join(lines)


def main_asks(args: argparse.Namespace) -> int:
    conversations = load_turns(args.file, args.cases)
    llm: Llm = live_llm() if args.llm else LabelIntake()
    name = (
        "giriş modeli + kod (agent.nodes.decide_intake)"
        if args.llm
        else (
            "etiketlerden sahte analiz + kod (LabelIntake: sahte model; sonraki turlar "
            "relation=yeni, `asks: none` turunda needed_facts=[]; model ölçülmez)"
        )
    )
    rows = asyncio.run(asks_layer(conversations, llm, today_tr()))
    print(render_asks(rows, name))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "classifier": "intake_llm" if args.llm else "label_intake",
            "file": str(args.file),
            "totals": asks_totals(rows),
            "turns": [asdict(r) for r in rows],
        }
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The question type eval (task 26a, 26b).")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument(
        "--llm", action="store_true", help="the real intake model after the code layer (paid)"
    )
    parser.add_argument("--json", type=Path, help="write the report as JSON")
    parser.add_argument(
        "--asks",
        action="store_true",
        help="the intake's decision per turn: type, topic, scope, relation, facts asked",
    )
    parser.add_argument(
        "--cases",
        type=Path,
        help=(
            "with --asks: the folder of the `case:` turns' <id>.yaml files (default: cases/ next "
            "to --file, else the repository's eval/cases)"
        ),
    )
    args = parser.parse_args(argv)
    if args.asks:
        return main_asks(args)
    questions = load_questions(args.file)
    classifier: Classifier = code_layer
    name, title = "code_layer", "kod katmanı (agent.classify)"
    if args.llm:
        found = asyncio.run(model_layer([q.question for q in questions], live_llm()))
        classifier = found.__getitem__
        name, title = "code_and_model", "kod katmanı + giriş modeli (agent.classify)"
    report = evaluate(questions, classifier)
    print("\n".join(counts(questions)))
    print()
    print(render(report, title, code_only=not args.llm))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        payload = {"classifier": name, "file": str(args.file), **report.as_json()}
        if not args.llm:
            payload["domain_note"] = CODE_DOMAIN_NOTE
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
