"""Claude subscription OAuth tokens for the model calls of the test phase (task 28).

A pool of `CLAUDE_CODE_OAUTH_TOKEN_1..N`. Before a call the pool probes the keys in order (a
`max_tokens: 1` request whose rate-limit headers say how much of the 5-hour and the 7-day window
is used) and gives the first one under both of its ceilings. With no token set there is no pool
and the calls go out with the API key, as before.

A token is never logged or traced: a key is named by its position in the pool.
"""

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import anthropic
from anthropic import AsyncAnthropic
from pydantic import SecretStr

logger = logging.getLogger("agent.credentials")

# A subscription token is a Claude Code credential: the backend refuses (429) a request of
# claude-sonnet-5-5 whose `system` does not open with this exact text as its own block.
IDENTITY = "You are Claude Code, Anthropic's official CLI for Claude."
OAUTH_BETA = "oauth-2025-04-20"
TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"
LIMIT_5H_VAR = "CLAUDE_OAUTH_LIMIT_5H"
LIMIT_7D_VAR = "CLAUDE_OAUTH_LIMIT_7D"
UTIL_5H = "anthropic-ratelimit-unified-5h-utilization"
UTIL_7D = "anthropic-ratelimit-unified-7d-utilization"
PROBE_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class PoolKey:
    """One token and the share (0 to 1) of each window it may be used up to."""

    index: int
    token: SecretStr
    limit_5h: float = 1.0
    limit_7d: float = 1.0


def _limit(environ: Mapping[str, str], name: str) -> float:
    raw = environ.get(name, "").strip()
    if not raw:
        return 1.0
    try:
        value = float(raw)
    except ValueError:
        logger.warning("%s is not a number: no ceiling for this key", name)
        return 1.0
    return min(1.0, max(0.0, value))


def keys_from_env(environ: Mapping[str, str]) -> list[PoolKey]:
    """`CLAUDE_CODE_OAUTH_TOKEN_1..N` in order (the list ends at the first gap). An empty
    variable counts as unset. The unnumbered `CLAUDE_CODE_OAUTH_TOKEN` is not read: it is the
    variable Claude Code itself uses, and a developer's shell that exports it must not switch
    the agent to the subscription token unasked."""
    tokens: list[str] = []
    while token := environ.get(f"{TOKEN_VAR}_{len(tokens) + 1}", "").strip():
        tokens.append(token)
    return [
        PoolKey(
            index,
            SecretStr(token),
            _limit(environ, f"{LIMIT_5H_VAR}_{index}"),
            _limit(environ, f"{LIMIT_7D_VAR}_{index}"),
        )
        for index, token in enumerate(tokens, start=1)
    ]


def oauth_client(token: SecretStr) -> AsyncAnthropic:
    """Bearer auth with the OAuth beta header; with an explicit token the SDK does not read
    `ANTHROPIC_API_KEY`. No network retries: a 429 is the pool's to handle."""
    return AsyncAnthropic(
        auth_token=token.get_secret_value(),
        default_headers={"anthropic-beta": OAUTH_BETA},
        max_retries=0,
    )


class OAuthPool:
    def __init__(
        self,
        keys: list[PoolKey],
        probe_model: str,
        cache_seconds: float = 30.0,
        *,
        client_factory: Callable[[SecretStr], AsyncAnthropic] = oauth_client,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._keys = keys
        self._probe_model = probe_model
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._clients = {key.index: client_factory(key.token) for key in keys}
        # index -> (when probed, 5h utilization, 7d utilization); only successful probes.
        self._probed: dict[int, tuple[float, float, float]] = {}
        # index -> the time until which a key that answered 429 is skipped.
        self._cooling: dict[int, float] = {}
        self._disabled: set[int] = set()

    def __len__(self) -> int:
        return len(self._keys)

    def client(self, key: PoolKey) -> AsyncAnthropic:
        return self._clients[key.index]

    async def select(self) -> PoolKey | None:
        """The first key under both of its ceilings, or None. A key whose usage could not be
        read (the probe failed for a passing reason, or came back without the headers) is given
        too: the call itself then says whether the key works, and a passing failure is not
        mistaken for a used-up quota."""
        for key in self._keys:
            if key.limit_5h <= 0 or key.limit_7d <= 0 or self._skipped(key):
                continue
            used = await self._utilization(key)
            if used is None:
                if self._skipped(key):
                    continue
                return key
            if used[0] < key.limit_5h and used[1] < key.limit_7d:
                return key
        return None

    def _skipped(self, key: PoolKey) -> bool:
        return key.index in self._disabled or self._cooling.get(key.index, 0.0) > self._clock()

    def cool_down(self, key: PoolKey) -> None:
        """A real call on this key answered 429: skip it for one cache period."""
        self._cooling[key.index] = self._clock() + self._cache_seconds
        self._probed.pop(key.index, None)
        logger.warning("oauth key %d: rate limited, skipped for now", key.index)

    def disable(self, key: PoolKey) -> None:
        """The token was refused (401 / 403): out of the pool until the process restarts."""
        self._disabled.add(key.index)
        logger.warning("oauth key %d: refused by the provider, disabled", key.index)

    async def _utilization(self, key: PoolKey) -> tuple[float, float] | None:
        now = self._clock()
        cached = self._probed.get(key.index)
        if cached is not None and now - cached[0] < self._cache_seconds:
            return cached[1], cached[2]
        self._probed.pop(key.index, None)
        try:
            response = await self._clients[key.index].messages.with_raw_response.create(
                model=self._probe_model,
                max_tokens=1,
                system=[{"type": "text", "text": IDENTITY}],
                messages=[{"role": "user", "content": "x"}],
                timeout=PROBE_TIMEOUT_SECONDS,
            )
        except anthropic.APIStatusError as exc:
            if exc.status_code in (401, 403):
                self.disable(key)
            elif exc.status_code == 429:
                self.cool_down(key)
            else:
                logger.warning("oauth key %d: probe failed (http %d)", key.index, exc.status_code)
            return None
        except anthropic.APIError as exc:
            logger.warning("oauth key %d: probe failed (%s)", key.index, type(exc).__name__)
            return None
        try:
            used = float(response.headers[UTIL_5H]), float(response.headers[UTIL_7D])
        except (KeyError, ValueError):
            logger.warning("oauth key %d: no rate-limit headers, usage unknown", key.index)
            return None
        self._probed[key.index] = (now, *used)
        return used
