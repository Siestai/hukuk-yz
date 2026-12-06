"""The model calls: typed output, counted into the trace of the node."""

import json
import logging
from dataclasses import dataclass

import pytest
from agent_fakes import FakeAnthropic, pool_key
from pydantic import BaseModel
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage

from agent.credentials import IDENTITY, OAUTH_BETA
from agent.llm import Llm, LlmUnavailable, Models, _cost, pool_from_env
from agent.settings import LlmSettings
from agent.trace import current_trace

SONNET = "anthropic:claude-sonnet-5-5"


class Out(BaseModel):
    word: str


async def test_a_call_returns_the_typed_output_and_counts_its_tokens() -> None:
    fast, strong = (
        TestModel(custom_output_args={"word": "hızlı"}),
        TestModel(custom_output_args={"word": "güçlü"}),
    )
    llm = Llm(Models(fast, strong))

    async with current_trace().node("intake", {}) as record:
        quick = await llm.run("fast", Out, "talimat", "soru")
        deep = await llm.run("strong", Out, "talimat", "soru")

    assert (quick.word, deep.word) == ("hızlı", "güçlü")
    assert record.input_tokens > 0 and record.output_tokens > 0
    assert record.models == ["test:test"]
    assert record.cost is None
    assert record.auth_modes == [] and llm.auth_modes == set()


async def test_with_a_pool_a_call_goes_out_on_the_subscription_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "api-key")
    api = FakeAnthropic()
    llm = Llm(Models(SONNET, SONNET), api.pool(pool_key(1)))

    async with current_trace().node("draft", {}) as record:
        out = await llm.run("strong", Out, "talimat", "soru")

    (call,) = api.calls()
    body = json.loads(call.content)
    assert out.word == "evet"
    assert call.headers["authorization"] == "Bearer token-1"
    assert call.headers["anthropic-beta"] == OAUTH_BETA and "x-api-key" not in call.headers
    # The identity is its own first block; the instructions follow untouched.
    assert [block["text"] for block in body["system"]] == [IDENTITY, "talimat"]
    assert body["model"] == "claude-sonnet-5-5"
    assert record.models == [SONNET] and record.cost is not None
    assert record.auth_modes == ["oauth"] and record.key_indexes == [1]
    assert llm.auth_modes == {"oauth"}


async def test_a_rate_limited_key_gives_way_to_the_next_and_returns_later() -> None:
    now = [0.0]
    api = FakeAnthropic(status={"token-1": 429})
    pool = api.pool(pool_key(1), pool_key(2), clock=lambda: now[0])
    llm = Llm(Models(SONNET, SONNET), pool)

    async with current_trace().node("draft", {}) as record:
        await llm.run("strong", Out, "talimat", "soru")
    now[0] = 31.0
    later = await pool.select()

    assert [c.headers["authorization"] for c in api.calls()] == ["Bearer token-1", "Bearer token-2"]
    assert record.key_indexes == [1, 2] and record.input_tokens == 10
    assert later is not None and later.index == 1


async def test_a_key_refused_on_the_call_is_out_for_good() -> None:
    now = [0.0]
    api = FakeAnthropic(status={"token-1": 401})
    pool = api.pool(pool_key(1), pool_key(2), clock=lambda: now[0])
    llm = Llm(Models(SONNET, SONNET), pool)

    await llm.run("strong", Out, "talimat", "soru")
    now[0] = 1000.0
    later = await pool.select()

    assert [c.headers["authorization"] for c in api.calls()] == ["Bearer token-1", "Bearer token-2"]
    assert later is not None and later.index == 2


async def test_the_tokens_of_a_failed_attempt_are_counted() -> None:
    """Key 1 is rate limited, key 2 answers outside the schema until the retries are spent:
    what key 2 used is in the trace, with the key it ran on."""
    api = FakeAnthropic(status={"token-1": 429}, output={"wrong": 1})
    llm = Llm(Models(SONNET, SONNET), api.pool(pool_key(1), pool_key(2)))

    async with current_trace().node("draft", {}) as record:
        with pytest.raises(UnexpectedModelBehavior):
            await llm.run("strong", Out, "talimat", "soru")

    spent = [c for c in api.calls() if c.headers["authorization"] == "Bearer token-2"]
    assert len(spent) == 3 and record.input_tokens == 30 and record.output_tokens == 15
    assert record.auth_modes == ["oauth"] and record.cost is not None


@dataclass
class RunResult:
    output: Out
    usage: RunUsage


class Recorded:
    """In place of `Agent`: keeps what each agent was built with, answers without a model."""

    built: list[dict[str, object]]

    def __init__(self, model: object, **kwargs: object) -> None:
        type(self).built.append({"model": model, **kwargs})

    async def run(self, prompt: str) -> RunResult:
        return RunResult(Out(word="tamam"), RunUsage(input_tokens=7, output_tokens=3))


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    Recorded.built = []
    monkeypatch.setattr("agent.llm.Agent", Recorded)
    return Recorded.built


async def test_without_a_pool_the_call_is_the_one_it_always_was(
    recorded: list[dict[str, object]],
) -> None:
    llm = Llm(Models(SONNET, SONNET))

    async with current_trace().node("draft", {}) as record:
        await llm.run("strong", Out, "talimat", "soru")

    (built,) = recorded
    # The model by its name (the SDK reads the API key itself), no identity before the instructions.
    assert built["model"] == SONNET and built["system_prompt"] == ()
    assert built["instructions"] == "talimat"
    assert record.auth_modes == ["api"] and record.key_indexes == []


async def test_with_no_key_under_its_ceilings_the_api_key_takes_the_call(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, object]]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "api-key")
    api = FakeAnthropic(used={"token-1": (1.0, 0.0)})
    llm = Llm(Models(SONNET, SONNET), api.pool(pool_key(1)))

    async with current_trace().node("draft", {}) as record:
        out = await llm.run("strong", Out, "talimat", "soru")

    (built,) = recorded
    assert out.word == "tamam" and api.calls() == []
    assert built["model"] == SONNET and built["system_prompt"] == ()
    assert record.auth_modes == ["api"] and llm.auth_modes == {"api"} and not llm.quota_exhausted


async def test_with_no_key_left_and_no_api_key_the_run_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    api = FakeAnthropic(used={"token-1": (1.0, 0.0)})
    llm = Llm(Models(SONNET, SONNET), api.pool(pool_key(1)))

    with pytest.raises(LlmUnavailable):
        await llm.run("fast", Out, "talimat", "soru")

    assert api.calls() == [] and llm.quota_exhausted


async def test_a_model_that_is_not_anthropics_never_asks_the_pool() -> None:
    api = FakeAnthropic()
    model = TestModel(custom_output_args={"word": "sahte"})
    llm = Llm(Models(model, model), api.pool(pool_key(1)))

    assert (await llm.run("fast", Out, "talimat", "soru")).word == "sahte"
    assert api.requests == []


def test_the_pool_is_built_from_the_environment_and_only_when_a_token_is_set(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = LlmSettings()

    assert pool_from_env(settings, {"ANTHROPIC_API_KEY": "k"}) is None
    with caplog.at_level(logging.WARNING, logger="agent.llm"):
        pool = pool_from_env(settings, {"CLAUDE_CODE_OAUTH_TOKEN_1": "sk-ant-oat-secret"})

    assert pool is not None and len(pool) == 1
    assert "test phase" in caplog.text and "sk-ant" not in caplog.text


@pytest.mark.parametrize(
    ("model", "expected"),
    [("anthropic:claude-sonnet-5-5", 0.003), ("anthropic:claude-haiku-4-5-20251001", 0.0015)],
)
def test_the_cost_of_a_known_model_comes_from_its_price(model: str, expected: float) -> None:
    assert _cost(model, 1000, 100) == pytest.approx(expected)


def test_the_cost_of_an_unknown_model_is_unknown() -> None:
    assert _cost("test:test", 1000, 100) is None


@pytest.mark.parametrize(
    "instruction_name",
    [
        "INTAKE_INSTRUCTIONS",
        "HOLDING_INSTRUCTIONS",
        "DRAFT_INSTRUCTIONS",
        "REWRITE_INSTRUCTIONS",
        "REQUEST_VALID",
        "REQUEST_INVENTED",
        "REQUEST_MISSING",
        "REWRITE_STRUCTURE",
        "REQUEST_WIRE_VALID",
        "REQUEST_WIRE_MISSING",
        "REQUEST_WIRE_UNKNOWN",
        "REQUEST_WIRE_NULL",
        "REQUEST_WIRE_REWRITE",
        "REQUEST_WIRE_REWRITE_CITATION",
    ],
)
@pytest.mark.parametrize("private_retries_zero", [False, True])
async def test_conditional_register_contract_reaches_openai_typed_payload(
    instruction_name: str,
    private_retries_zero: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import socket

    import httpx2 as httpx
    from agent_fakes import draft
    from openai import AsyncOpenAI
    from pydantic_ai.exceptions import UnexpectedModelBehavior
    from pydantic_ai.models import override_allow_model_requests
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    from agent import prompts
    from agent.llm_schemas import DraftOutput, draft_output_type
    from agent.topics import get_topic
    from hukuk_models.chat import CaseFacts, Fact

    def no_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError("sockets disabled")

    monkeypatch.setattr(socket.socket, "connect", no_socket)
    monkeypatch.setattr(socket.socket, "connect_ex", no_socket)
    monkeypatch.setattr(socket, "getaddrinfo", no_socket)
    if private_retries_zero:
        monkeypatch.setattr("agent.llm.RETRIES", 0)
    max_calls = 1 if private_retries_zero else 3
    constrained = instruction_name.startswith("REQUEST") or instruction_name == "REWRITE_STRUCTURE"
    invalid = instruction_name in {
        "REQUEST_INVENTED",
        "REQUEST_MISSING",
        "REWRITE_STRUCTURE",
        "REQUEST_WIRE_MISSING",
        "REQUEST_WIRE_UNKNOWN",
        "REQUEST_WIRE_NULL",
        "REQUEST_WIRE_REWRITE_CITATION",
    }
    instructions = getattr(prompts, instruction_name, prompts.DRAFT_INSTRUCTIONS)
    if "REWRITE" in instruction_name:
        instructions = prompts.REWRITE_INSTRUCTIONS
    original = "Kayıt çalışıyorsa ne olur?"
    payload = draft(missing=False)
    payload["missing_info"] = [
        {"fact_key": key, "condition": "Bilinmezse", "result": "Belirlenememektedir."}
        for key in ("bildirim_tarihi", "kisaltma")
    ]
    output_type = DraftOutput
    if constrained:
        facts = CaseFacts(
            title="Olay",
            facts=[Fact(key=k, label=k, status="unknown") for k in ("bildirim_tarihi", "kisaltma")],
        )
        original_output = (
            DraftOutput.model_validate(payload)
            if instruction_name
            in {"REWRITE_STRUCTURE", "REQUEST_WIRE_REWRITE", "REQUEST_WIRE_REWRITE_CITATION"}
            else None
        )
        output_type = draft_output_type(get_topic("ise_iade"), facts, original=original_output)
        if instruction_name == "REQUEST_INVENTED":
            payload["missing_info"][0]["fact_key"] = "fesih_olayinin_varligi_ve_bildirim_tarihi"
        elif instruction_name == "REQUEST_MISSING":
            payload["missing_info"].pop()
        elif instruction_name == "REWRITE_STRUCTURE":
            payload["points"][0]["citations"][0]["source_id"] = "changed"
    expected = DraftOutput.model_validate(payload).model_dump()
    prompt_draft = (
        original_output.model_dump_json()
        if constrained and original_output is not None
        else json.dumps(payload, ensure_ascii=False)
    )
    if instruction_name.startswith("REQUEST_WIRE"):
        entries = payload["missing_info"]
        payload["missing_info"] = {"critical": {entry["fact_key"]: entry for entry in entries}}
        if instruction_name == "REQUEST_WIRE_MISSING":
            del payload["missing_info"]["critical"]["kisaltma"]
        elif instruction_name == "REQUEST_WIRE_UNKNOWN":
            payload["missing_info"]["critical"]["invented"] = entries[0]
        elif instruction_name == "REQUEST_WIRE_NULL":
            payload["missing_info"]["critical"]["kisaltma"]["fact_key"] = None
        elif instruction_name == "REQUEST_WIRE_REWRITE_CITATION":
            payload["points"][0]["citations"][0]["quote"] = "changed"
    prompt = prompts.rewrite_prompt(prompt_draft, ["çalışıyorsa"], question=original)
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "offline.invalid"
        body = json.loads(request.content)
        calls.append(body)
        assert len(calls) <= (max_calls if invalid else 1)
        system = body["messages"][0]["content"]
        assert system == instructions
        for text in (
            "-iyorsa/-ıyorsa/-uyorsa/-üyorsa",
            "karşılayabiliyorsa",
            "missing_info.condition/result",
            "title",
            "fact_value",
            "used_for",
        ):
            assert text in system
        assert body["messages"][1]["content"] == prompt
        outgoing_draft = json.loads(body["messages"][1]["content"].rsplit("\n\n", 1)[1])
        assert isinstance(outgoing_draft["missing_info"], list)
        if constrained and original_output is not None:
            assert outgoing_draft == original_output.model_dump()
        tool = body["tools"][0]["function"]
        assert tool["parameters"]["additionalProperties"] is False
        missing_name = "RequestMissingDraft" if constrained else "MissingDraft"
        missing_properties = tool["parameters"]["$defs"][missing_name]["properties"]
        assert "question" not in missing_properties
        if constrained:
            schema = tool["parameters"]
            assert "missing_info" in schema["required"]
            assert schema["properties"]["missing_info"] == {"$ref": "#/$defs/MissingInfoCoverage"}
            assert schema["$defs"]["CriticalMissingInfo"]["required"] == [
                "bildirim_tarihi",
                "kisaltma",
            ]
            assert schema["$defs"]["CriticalMissingInfo"]["additionalProperties"] is False
            variants = missing_properties["fact_key"]["anyOf"]
            assert next(v["enum"] for v in variants if "enum" in v) == [
                f.key for f in get_topic("ise_iade").facts
            ]
            if len(calls) == 1:
                print(
                    json.dumps(
                        {"scenario": instruction_name, "provider_schema": tool["parameters"]},
                        ensure_ascii=False,
                    )
                )
        return httpx.Response(
            200,
            json={
                "id": "offline",
                "object": "chat.completion",
                "created": 0,
                "model": "offline",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "id": "out",
                                    "type": "function",
                                    "function": {
                                        "name": tool["name"],
                                        "arguments": json.dumps(payload),
                                    },
                                }
                            ],
                        },
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        provider = OpenAIProvider(
            openai_client=AsyncOpenAI(
                api_key="offline-placeholder",
                base_url="https://offline.invalid/v1",
                http_client=client,
                max_retries=0,
            )
        )
        model = OpenAIChatModel("offline", provider=provider)
        with override_allow_model_requests(True):
            if invalid:
                with pytest.raises(UnexpectedModelBehavior):
                    await Llm(Models(model, model)).run("strong", output_type, instructions, prompt)
            else:
                result = await Llm(Models(model, model)).run(
                    "strong", output_type, instructions, prompt
                )
                assert result.model_dump() == expected
    assert len(calls) == (max_calls if invalid else 1)


async def test_a_draft_with_every_critical_fact_unknown_is_not_sent_as_a_strict_grammar() -> None:
    """Anthropic compiles a strict schema (Native Output, `strict` tools) into a grammar and
    rejects the request when it is too large; the request-local draft schema grows with every
    critical unknown fact (eval r1: 6 or more were rejected). Its constraints are checked by
    Pydantic and retried instead, so the schema goes out as a plain output tool."""
    import json
    from typing import Any

    import httpx2 as httpx
    from anthropic import AsyncAnthropic
    from pydantic_ai.exceptions import ModelRequestRejectedError
    from pydantic_ai.models import override_allow_model_requests
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    from agent.llm_schemas import draft_output_type
    from agent.topics import TOPICS_DIR, get_topic
    from hukuk_models.chat import CaseFacts, Fact

    topic = max(
        (get_topic(p.stem) for p in TOPICS_DIR.glob("*.yaml")),
        key=lambda t: sum(f.critical for f in t.facts),
    )
    facts = CaseFacts(
        title="Olay", facts=[Fact(key=f.key, label=f.label, status="unknown") for f in topic.facts]
    )
    sent: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "offline.invalid"
        sent.append(json.loads(request.content))
        error = {"type": "invalid_request_error", "message": "offline"}
        return httpx.Response(400, json={"type": "error", "error": error})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        anthropic = AsyncAnthropic(
            api_key="offline-placeholder",
            base_url="https://offline.invalid",
            http_client=client,
            max_retries=0,
        )
        model = AnthropicModel(
            "claude-sonnet-5-5", provider=AnthropicProvider(anthropic_client=anthropic)
        )
        with override_allow_model_requests(True), pytest.raises(ModelRequestRejectedError):
            await Llm(Models(model, model)).run(
                "strong", draft_output_type(topic, facts), "talimat", "soru"
            )

    (body,) = sent
    assert "output_config" not in body
    (tool,) = body["tools"]
    assert "strict" not in tool
    assert "critical" in json.dumps(tool["input_schema"])
