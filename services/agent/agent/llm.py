"""The model calls: typed (Pydantic AI validates the output and asks again on a validation
failure) and counted into the trace of the node that makes them."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from genai_prices import Usage, calc_price
from pydantic_ai import Agent, ToolOutput, capture_run_messages
from pydantic_ai.exceptions import ModelAuthenticationError, ModelRateLimitError
from pydantic_ai.messages import ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider

from agent.credentials import IDENTITY, OAuthPool, PoolKey, keys_from_env
from agent.settings import LlmSettings
from agent.trace import current_record

logger = logging.getLogger("agent.llm")

Tier = Literal["fast", "strong"]
# The output is checked against the schema this many times more before the call fails.
RETRIES = 2
ANTHROPIC = "anthropic:"
API_KEY_VAR = "ANTHROPIC_API_KEY"
# A call that a key refused is tried on the next key this many times in all.
KEY_ATTEMPTS = 2
AuthMode = Literal["oauth", "api"]


class StopRun(Exception):
    """An error that must stop the run (a spend cap passed), never one a node may fail open on."""


class LlmUnavailable(StopRun):
    """No subscription key is under its ceilings and there is no API key to fall back on."""


@dataclass(frozen=True)
class Models:
    """A model is a Pydantic AI model name ("anthropic:claude-sonnet-5-5") or a model object
    (the tests give a `TestModel` or a `FunctionModel`)."""

    fast: Model | str
    strong: Model | str


def _model_name(model: Model | str) -> str:
    return model if isinstance(model, str) else f"{model.system}:{model.model_name}"


def _cost(model: Model | str, input_tokens: int, output_tokens: int) -> float | None:
    name = _model_name(model)
    provider, _, model_id = name.partition(":")
    try:
        price = calc_price(
            Usage(input_tokens=input_tokens, output_tokens=output_tokens),
            model_ref=model_id,
            provider_id=provider,
        )
    except LookupError:
        return None
    return float(price.total_price)


def pool_from_env(
    settings: LlmSettings, environ: Mapping[str, str] | None = None
) -> OAuthPool | None:
    """The subscription-token pool of the test phase (task 28), or None when no token is set."""
    keys = keys_from_env(os.environ if environ is None else environ)
    if not keys:
        return None
    logger.warning(
        "subscription OAuth mode with %d key(s): for the test phase only (task 28)", len(keys)
    )
    return OAuthPool(
        keys, settings.claude_oauth_probe_model, settings.claude_oauth_probe_cache_seconds
    )


class Llm:
    def __init__(self, models: Models, pool: OAuthPool | None = None) -> None:
        self._models = models
        self._pool = pool
        self._oauth_models: dict[tuple[str, int], Model] = {}
        # What the calls of this object ran on, and whether the pool ran dry with no fallback.
        self.auth_modes: set[AuthMode] = set()
        self.quota_exhausted = False

    async def run[T](self, tier: Tier, output_type: type[T], instructions: str, prompt: str) -> T:
        model = self._models.fast if tier == "fast" else self._models.strong
        if not (isinstance(model, str) and model.startswith(ANTHROPIC)):
            return await self._call(
                model, _model_name(model), None, output_type, instructions, prompt
            )
        if self._pool is None:
            return await self._call(model, model, "api", output_type, instructions, prompt)
        for _ in range(KEY_ATTEMPTS):
            key = await self._pool.select()
            if key is None:
                break
            try:
                return await self._call(
                    self._oauth_model(model, key), model, key, output_type, instructions, prompt
                )
            except ModelRateLimitError:
                self._pool.cool_down(key)
            except ModelAuthenticationError:
                self._pool.disable(key)
        if os.environ.get(API_KEY_VAR):
            return await self._call(model, model, "api", output_type, instructions, prompt)
        self.quota_exhausted = True
        raise LlmUnavailable

    def _oauth_model(self, name: str, key: PoolKey) -> Model:
        assert self._pool is not None
        if (name, key.index) not in self._oauth_models:
            provider = AnthropicProvider(anthropic_client=self._pool.client(key))
            self._oauth_models[name, key.index] = AnthropicModel(
                name.removeprefix(ANTHROPIC), provider=provider
            )
        return self._oauth_models[name, key.index]

    async def _call[T](
        self,
        model: Model | str,
        name: str,
        auth: PoolKey | Literal["api"] | None,
        output_type: type[T],
        instructions: str,
        prompt: str,
    ) -> T:
        """One typed call. `auth` is the pool key it runs on, "api" for the API key, None for a
        model that is not Anthropic's (a test model, another provider)."""
        oauth = isinstance(auth, PoolKey)
        # A plain (not strict) output tool: Anthropic compiles a strict schema (Native Output or a
        # strict tool) into a grammar and rejects the request when it is too large, and the
        # request-local draft schema grows with each critical unknown fact. Pydantic checks it.
        # On a subscription token the system prompt opens with the Claude Code identity as its
        # own block (Pydantic AI sends the system prompt and the instructions as two blocks).
        agent = Agent(
            model,
            output_type=ToolOutput(output_type, strict=False),
            system_prompt=IDENTITY if oauth else (),
            instructions=instructions,
            retries=RETRIES,
        )
        mode: AuthMode | None = "oauth" if oauth else auth  # type: ignore[assignment]
        if mode is not None:
            self.auth_modes.add(mode)

        def count(input_tokens: int, output_tokens: int) -> None:
            if (record := current_record()) is not None:
                record.add_usage(
                    name,
                    input_tokens,
                    output_tokens,
                    _cost(name, input_tokens, output_tokens),
                    auth_mode=mode,
                    key_index=auth.index if isinstance(auth, PoolKey) else None,
                )

        # Each attempt counts its own tokens, also when it fails (the schema retries spent, a
        # provider error after an answer): a call tried on a second key or on the API key is
        # another agent run, and one capture block sees only the first run made inside it.
        with capture_run_messages() as messages:
            try:
                result = await agent.run(prompt)
            except Exception:
                used = [m.usage for m in messages if isinstance(m, ModelResponse)]
                count(sum(u.input_tokens for u in used), sum(u.output_tokens for u in used))
                raise
        count(result.usage.input_tokens, result.usage.output_tokens)
        return result.output
