"""The question type eval (task 26a, classifier of task 26b).

    python -m agent.eval_types [--file PATH] [--llm] [--json PATH]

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
"""

import argparse
import asyncio
import json
import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, get_args

import yaml

from agent import prompts
from agent.classify import classify, code_signal, statute_numbers
from agent.llm import Llm, Models
from agent.llm_schemas import IntakeOutput
from agent.settings import LlmSettings
from agent.topics import GENERAL, get_topic, load_topics
from hukuk_models.chat import QuestionType
from hukuk_models.law_domain import LawDomain, statutes_domain

TYPES: tuple[str, ...] = get_args(QuestionType)
DOMAINS: tuple[str, ...] = get_args(LawDomain)
DEFAULT_FILE = Path(__file__).parents[3] / "eval" / "question_types.yaml"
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
                prompts.intake_prompt(question, topics, None),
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
    return Llm(Models(settings.agent_model_fast, settings.agent_model_strong))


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The question type eval (task 26a, 26b).")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument(
        "--llm", action="store_true", help="the real intake model after the code layer (paid)"
    )
    parser.add_argument("--json", type=Path, help="write the report as JSON")
    args = parser.parse_args(argv)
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
