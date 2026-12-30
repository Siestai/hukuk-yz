"""Fakes for the agent tests: a knowledge base with a few statute passages, and a scripted model
(Pydantic AI `FunctionModel`) that answers by the kind of output the node asks for."""

import json
import os
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropic
from pydantic import SecretStr
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent.api import Graph, RunRequest, turn_events
from agent.credentials import OAUTH_BETA, OAuthPool, PoolKey
from agent.kb import (
    GROUP_CATEGORIES,
    Domain,
    KbHit,
    KbMatch,
    Unreadable,
    UnreadableReason,
    split_statutes,
)
from agent.sources import covers
from agent.topics import get_topic
from agent.trace import Tracing
from hukuk_models.chat import ClarificationAnswer

QUESTION = "5 ay kıdeme sahip bir işçi. İşe iade davası açabilir mi gerekçesi ile birlikte açıkla"
ANSWERS = {
    "q1": "gte_30",
    "q2": "belirsiz",
    "q3": "2026-10-03",
    "q4": "hayir",
    "q5": "hayir",
}

M18_1 = (
    "Otuz veya daha fazla işçi çalıştıran işyerlerinde en az altı aylık kıdemi olan işçinin "
    "belirsiz süreli iş sözleşmesini fesheden işveren"
)
M18_4 = "aynı işverenin bir veya değişik işyerlerinde geçen süreler birleştirilerek hesap edilir"
M18_UNDERGROUND = "Yer altı işlerinde çalışan işçilerde kıdem şartı aranmaz"
M17_4 = "Bildirim şartına uymayan taraf, bildirim süresine ilişkin ücret tutarında tazminat"
M102_5 = (
    "İdarî para cezalarının, Kuruma itiraz edilmeden veya yargı yoluna başvurulmadan önce "
    "tebliğ tarihinden itibaren onbeş gün içinde peşin ödenmesi halinde, bunun dörtte üçü "
    "tahsil edilir."
)


def hit(
    source_id: str,
    ref: str,
    title: str,
    *passages: str,
    category: str = "statute",
    valid_from: date | None = None,
    valid_to: date | None = None,
    review_status: str = "approved",
    band: str | None = None,
    kind: str | None = None,
    legal_status: str | None = None,
) -> KbHit:
    offset = 0
    matches = []
    for i, text in enumerate(passages):
        matches.append(
            KbMatch(
                chunk_id=f"{source_id}#{i}",
                text=text,
                char_start=offset,
                char_end=offset + len(text),
            )
        )
        offset += len(text) + 1
    return KbHit.model_validate(
        {
            "source_id": source_id,
            "category": category,
            "title": title,
            "ref": ref,
            "review_status": review_status,
            "band": band,
            "verification": None,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "kind": kind,
            "legal_status": legal_status,
            "matches": [m.model_dump() for m in matches],
        }
    )


def labour_law_hits() -> list[KbHit]:
    """4857 m.18 and m.17, 5510 m.102: enough for the SB-001 and SB-016 flows."""
    return [
        hit(
            "statute:4857:m18",
            "4857 m.18",
            "4857 sayılı İş Kanunu m.18",
            f"(1) {M18_1}",
            f"(4) {M18_4}",
            f"(1) {M18_UNDERGROUND}",
        ),
        hit("statute:4857:m17", "4857 m.17", "4857 sayılı İş Kanunu m.17", M17_4),
        hit(
            "statute:5510:m102",
            "5510 m.102",
            "5510 sayılı Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu m.102",
            f"(5) {M102_5}",
        ),
    ]


class FakeKb:
    """`/kb/search` over a list of hits: a query that is a künye finds the source it covers, any
    other query the sources that share a word of it. A genelge section is read whole by its
    künye; `unreadable` gives the reason of one that is not ("gap")."""

    def __init__(
        self,
        hits: Sequence[KbHit] | None = None,
        unreadable: dict[str, UnreadableReason] | None = None,
        expired: Iterable[str] = (),
    ) -> None:
        self.hits = list(labour_law_hits() if hits is None else hits)
        self.unreadable = unreadable or {}
        # Sections the search still finds but the read returns in a wording that has ended.
        self.expired = set(expired)
        self.calls: list[dict[str, Any]] = []
        # The grouped searches: the query, the quotas and the domain asked.
        self.grouped_calls: list[dict[str, Any]] = []
        self.sections_read: list[str] = []
        self.units_read: list[str] = []

    async def search(
        self,
        q: str,
        *,
        categories: Sequence[str] = (),
        as_of: date | None = None,
        limit: int = 10,
    ) -> list[KbHit]:
        self.calls.append({"q": q, "categories": list(categories), "as_of": as_of})
        words = {w for w in q.casefold().split() if len(w) > 4}

        def found(h: KbHit) -> bool:
            text = " ".join(m.text or "" for m in h.matches).casefold()
            return covers(h.ref, q) or any(w in text for w in words)

        return [
            h
            for h in self.hits
            if found(h)
            and (not categories or h.category in categories)
            and (
                as_of is None
                or (
                    (h.valid_from is None or h.valid_from <= as_of)
                    and (h.valid_to is None or as_of < h.valid_to)
                )
            )
        ][:limit]

    async def search_grouped(
        self,
        q: str,
        *,
        quotas: Mapping[str, int],
        as_of: date | None = None,
        domain: Domain | None = None,
        laws: Sequence[str] = (),
    ) -> list[KbHit]:
        """Each list searched alone, `quotas[key]` hits of it, the statutes split by law as the
        knowledge base splits them (`split_statutes`; the real index also filters decisions by
        `domain`; the fake hits carry none, so it is only recorded)."""
        self.grouped_calls.append(
            {"q": q, "quotas": dict(quotas), "domain": domain, "as_of": as_of, "laws": list(laws)}
        )
        statutes = await self.search(q, categories=["statute"], as_of=as_of, limit=len(self.hits))
        found = split_statutes(statutes, quotas=quotas, laws=laws, as_of=as_of)
        for category in GROUP_CATEGORIES:
            if category != "statute" and quotas.get(category, 0) > 0:
                found += [
                    h.model_copy(update={"group": category})
                    for h in await self.search(
                        q, categories=[category], as_of=as_of, limit=quotas[category]
                    )
                ]
        return found

    async def read_article(self, ref: str, as_of: date) -> list[KbHit]:
        return await self.search(ref, categories=["statute"], as_of=as_of)

    async def read_section(self, ref: str, as_of: date) -> KbHit | Unreadable:
        self.sections_read.append(ref)
        found = next((h for h in self.hits if h.category == "admin_act" and h.ref == ref), None)
        if found is None or ref in self.unreadable:
            return Unreadable(self.unreadable.get(ref, "not_found"))
        ended = date.min if ref in self.expired else found.valid_to
        return found.model_copy(update={"complete": True, "valid_to": ended})

    async def read_unit(self, ref: str, as_of: date) -> list[KbHit] | Unreadable:
        """A unit of a yönetmelik, tebliğ or genel yazı by its künye: the hit of that künye, or
        the hits of its parts ("<key> m.4/1", "<key> m.4/2")."""
        self.units_read.append(ref)
        if ref in self.unreadable:
            return Unreadable(self.unreadable[ref])
        documents = [h for h in self.hits if h.category in ("regulation", "general_letter")]
        found = [h for h in documents if h.ref == ref] or [
            h for h in documents if h.ref.startswith(f"{ref}/")
        ]
        if not found:
            return Unreadable("not_found")
        if any(h.valid_from is not None and as_of < h.valid_from for h in found):
            return Unreadable("not_in_force")
        return [h.model_copy(update={"complete": True}) for h in found]


class FailingKb:
    """A knowledge base whose every search raises `error`."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def search(
        self,
        q: str,
        *,
        categories: Sequence[str] = (),
        as_of: date | None = None,
        limit: int = 10,
    ) -> list[KbHit]:
        raise self.error

    async def search_grouped(self, q: str, **kwargs: Any) -> list[KbHit]:
        raise self.error

    async def read_article(self, ref: str, as_of: date) -> list[KbHit]:
        raise self.error

    async def read_section(self, ref: str, as_of: date) -> KbHit | Unreadable:
        raise self.error

    async def read_unit(self, ref: str, as_of: date) -> list[KbHit] | Unreadable:
        raise self.error


INTAKE_SB001 = {
    "topic": "ise_iade",
    "title": "İşe iade, 5 ay kıdem",
    "event_date": None,
    "facts": [{"key": "kidem", "value": "5 ay", "status": "known"}],
    # Added by hand: this fixture predates the roles of the missing facts (task 29b-1), so the
    # facts the case asks are listed as `needed_facts`. `onceki_donem` is the template's default
    # (a partner decision), so it is assumed whatever the intake lists. The rule itself is proven
    # in test_topics and test_facts, not by this fixture.
    "needed_facts": [
        "isci_sayisi",
        "sozlesme_turu",
        "bildirim_tarihi",
        "onceki_donem",
        "yer_alti",
        "kisaltma",
    ],
}
INTAKE_SB016 = {
    "topic": "idari_para_cezasi",
    "title": "İdari para cezası, indirim",
    "needed_facts": [
        "fiil",
        "ceza_turu",
        "kendiliginden",
        "tutanakla_teslim",
        "odeme_sekli",
        "defter_turu",
    ],
    "facts": [
        {"key": "belge_30_gun", "value": "30 gün içinde verildi", "status": "known"},
        {"key": "odeme_15_gun", "value": "15 gün içinde ödenmedi", "status": "known"},
    ],
}


def row(
    source_id: str,
    quote: str,
    result: str = "met",
    sub: str | None = None,
    aspect: str | None = None,
) -> dict[str, Any]:
    """A holding row; `aspect` (task 26d) only when given, as a draft without one is written."""
    return {
        "source_id": source_id,
        "sub": sub,
        "condition": "Kıdem ve işçi sayısı şartı",
        "condition_quote": quote,
        "fact_value": "5 ay",
        "result": result,
        **({"aspect": aspect} if aspect is not None else {}),
    }


def draft(
    status: str = "conditional",
    *,
    points: list[dict[str, Any]] | None = None,
    missing: bool = True,
    topic_id: str = "ise_iade",
    headline: str = "İşe iade davası açılamamaktadır.",
    headline_rows: tuple[int, ...] = (1,),
) -> dict[str, Any]:
    cited = [{"source_id": "statute:4857:m18", "sub": "1", "quote": M18_1}]
    return {
        "status": status,
        "headline": headline,
        "headline_rows": list(headline_rows),
        "points": points
        if points is not None
        else [{"text": "Altı aylık kıdem şartı aranmaktadır.", "citations": cited}],
        # At most two branches (task 29b-2): the first two critical facts of the template, in its
        # order; the rest of the unknown critical facts are no branch.
        "missing_info": [
            {
                "fact_key": key,
                "condition": "Eksik olgu açıklanmalıdır.",
                "result": "Okunan destek yetersizse sonuç belirlenememektedir.",
            }
            for key in [f.key for f in get_topic(topic_id).facts if f.critical][:2]
        ]
        if missing
        else [],
        "reasoning_summary": "Hüküm haritasına göre kıdem şartı sağlanmamaktadır.",
    }


def general_draft(
    *,
    headline: str = "İşyeri bildirgesinin süresinde verilmemesi idari para cezası gerektirir.",
    source_id: str = "statute:5510:m102",
    quote: str = M102_5,
    missing: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """The draft of a bilgi question: `general`, the rule; its branches are what varies."""
    return {
        "status": "general",
        "headline": headline,
        "headline_rows": [1],
        "points": [
            {
                "text": "Peşin ödemede cezanın dörtte üçü tahsil edilir.",
                "citations": [{"source_id": source_id, "quote": quote}],
            }
        ],
        "missing_info": list(missing),
        "reasoning_summary": "Kural haritasındaki hükme göre ceza uygulanmaktadır.",
    }


@dataclass
class Script:
    """What the scripted model answers. `drafts` are used in turn (the last one repeats)."""

    intake: dict[str, Any] = field(default_factory=lambda: INTAKE_SB001)
    holding: dict[str, Any] = field(
        default_factory=lambda: {"rows": [row("statute:4857:m18", M18_1, sub="1")]}
    )
    # The holding map made again after the gate asked for a correction; None: `holding` again.
    holding_retry: dict[str, Any] | None = None
    drafts: list[dict[str, Any]] = field(default_factory=lambda: [draft()])
    rewrite: dict[str, Any] | None = None
    # What the ask guard (task 26c) reads in the message; by default nothing is stated in it.
    ask_guard: dict[str, Any] = field(default_factory=lambda: {"answers": []})
    # Raised by the ask guard's call instead of an answer (a model error, a timeout).
    ask_guard_error: Exception | None = None
    # What the gap read (task 39) names: `{"provisions": [{"ref", "reason"}]}`; by default none.
    gap_read: dict[str, Any] = field(default_factory=lambda: {"provisions": []})
    # Raised by the gap read's call instead of an answer.
    gap_read_error: Exception | None = None
    calls: list[tuple[str, str]] = field(default_factory=list)

    def of(self, kind: str) -> list[str]:
        return [prompt for k, prompt in self.calls if k == kind]


def _prompt(messages: list[ModelMessage]) -> str:
    return "\n".join(
        str(part.content)
        for message in messages
        for part in message.parts
        if isinstance(part, UserPromptPart)
    )


def scripted(script: Script) -> FunctionModel:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompt = _prompt(messages)
        properties = info.output_tools[0].parameters_json_schema["properties"]
        drafts_made = len(script.of("draft"))
        if "topic" in properties:
            kind, out = "intake", script.intake
        elif "provisions" in properties:
            script.calls.append(("gap_read", prompt))
            if script.gap_read_error is not None:
                raise script.gap_read_error
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        info.output_tools[0].name, json.dumps(script.gap_read, ensure_ascii=False)
                    )
                ]
            )
        elif "answers" in properties:
            script.calls.append(("ask_guard", prompt))
            if script.ask_guard_error is not None:
                raise script.ask_guard_error
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        info.output_tools[0].name, json.dumps(script.ask_guard, ensure_ascii=False)
                    )
                ]
            )
        elif "rows" in properties:
            retry = script.holding_retry if script.of("holding") else None
            kind, out = "holding", retry or script.holding
            if "RuleRowDraft" in json.dumps(info.output_tools[0].parameters_json_schema):
                # The map of rules of a bilgi question: the model writes no case fields.
                case_fields = {"fact_value", "result", "depends_on_facts"}
                out = {
                    "rows": [
                        {k: v for k, v in r.items() if k not in case_fields} for r in out["rows"]
                    ]
                }
        elif "Yasak biçimler" in prompt:
            kind, out = "rewrite", script.rewrite or script.drafts[-1]
        else:
            kind, out = "draft", script.drafts[min(drafts_made, len(script.drafts) - 1)]
        script.calls.append((kind, prompt))
        return ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, json.dumps(out, ensure_ascii=False))]
        )

    return FunctionModel(respond)


def require_database_url() -> str:
    """The database of the tests that need Postgres; they skip when DATABASE_URL is unset (CI
    sets it)."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    return url


async def turn(graph: Graph, request: RunRequest) -> list[Any]:
    with Tracing().run(request.thread_id) as trace:
        return [e async for e in turn_events(graph, request, trace)]


def ask(thread: str) -> RunRequest:
    return RunRequest(thread_id=thread, text=QUESTION)


def answer_all(thread: str, **override: str | None) -> RunRequest:
    """Answers q1..q6; an override of None answers "Bilmiyorum"."""
    given = {**ANSWERS, **override}
    return RunRequest(
        thread_id=thread,
        clarification_answers=[
            ClarificationAnswer(question_id=k, value=v)
            if v is not None
            else ClarificationAnswer(question_id=k, unknown=True)
            for k, v in given.items()
        ],
    )


def only[T](events: list[Any], kind: type[T]) -> T:
    found = [e for e in events if isinstance(e, kind)]
    assert len(found) == 1, [type(e).__name__ for e in events]
    return found[0]


def unique_thread() -> str:
    return f"t-{uuid.uuid4().hex[:8]}"


@dataclass
class FakeAnthropic:
    """The Anthropic API behind a subscription-token pool: a usage probe (`max_tokens: 1`) is
    answered with the utilization of the token it came with, any other request with the tool
    call in `output` (or the status in `status`, per token). Every request is kept."""

    used: dict[str, tuple[float, float]] = field(default_factory=dict)
    status: dict[str, int] = field(default_factory=dict)
    probe_status: dict[str, int] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=lambda: {"word": "evet"})
    headers: bool = True
    requests: list[httpx2.Request] = field(default_factory=list)

    def probes(self) -> list[httpx2.Request]:
        return [r for r in self.requests if json.loads(r.content)["max_tokens"] == 1]

    def calls(self) -> list[httpx2.Request]:
        return [r for r in self.requests if json.loads(r.content)["max_tokens"] != 1]

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        token = request.headers["authorization"].removeprefix("Bearer ")
        probe = json.loads(request.content)["max_tokens"] == 1
        status = (self.probe_status if probe else self.status).get(token, 200)
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": {"type": "x"}})
        five, seven = self.used.get(token, (0.0, 0.0))
        headers = (
            {
                "anthropic-ratelimit-unified-5h-utilization": str(five),
                "anthropic-ratelimit-unified-7d-utilization": str(seven),
            }
            if self.headers
            else {}
        )
        message: dict[str, Any] = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        if probe:
            done = message | {"content": [{"type": "text", "text": "x"}], "stop_reason": "end_turn"}
            return httpx2.Response(200, headers=headers, json=done)
        # Pydantic AI streams its requests: the answer is one tool call, as server-sent events.
        tool = {"type": "tool_use", "id": "tu_1", "name": "final_result", "input": {}}
        delta = {"type": "input_json_delta", "partial_json": json.dumps(self.output)}
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": tool},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                "usage": {"output_tokens": 5},
            },
            {"type": "message_stop"},
        ]
        stream = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(
            200, headers={**headers, "content-type": "text/event-stream"}, text=stream
        )

    def pool(self, *keys: PoolKey, clock: Callable[[], float] = lambda: 0.0) -> OAuthPool:
        def client(token: SecretStr) -> AsyncAnthropic:
            return AsyncAnthropic(
                auth_token=token.get_secret_value(),
                default_headers={"anthropic-beta": OAUTH_BETA},
                max_retries=0,
                http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(self._handle)),
            )

        return OAuthPool(list(keys), "claude-haiku-4-5", 30.0, client_factory=client, clock=clock)


def pool_key(index: int, limit_5h: float = 1.0, limit_7d: float = 1.0) -> PoolKey:
    return PoolKey(index, SecretStr(f"token-{index}"), limit_5h, limit_7d)
