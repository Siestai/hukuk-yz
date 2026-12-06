"""The subscription-token pool: which key a call gets, from the usage each token reports."""

import logging

import pytest
from agent_fakes import FakeAnthropic, pool_key

from agent.credentials import IDENTITY, OAUTH_BETA, keys_from_env


def test_the_numbered_tokens_are_the_pool_in_order_with_their_ceilings() -> None:
    keys = keys_from_env(
        {
            "CLAUDE_CODE_OAUTH_TOKEN_1": "one",
            "CLAUDE_CODE_OAUTH_TOKEN_2": " two ",
            "CLAUDE_CODE_OAUTH_TOKEN_4": "after the gap",
            "CLAUDE_OAUTH_LIMIT_5H_1": "0.5",
            "CLAUDE_OAUTH_LIMIT_7D_2": "7",
            "CLAUDE_OAUTH_LIMIT_5H_2": "çok",
        }
    )

    assert [(k.index, k.token.get_secret_value()) for k in keys] == [(1, "one"), (2, "two")]
    assert [(k.limit_5h, k.limit_7d) for k in keys] == [(0.5, 1.0), (1.0, 1.0)]


def test_only_the_numbered_tokens_make_a_pool() -> None:
    # The unnumbered variable is Claude Code's own: a shell that exports it changes nothing.
    assert keys_from_env({"CLAUDE_CODE_OAUTH_TOKEN": "claude code's"}) == []
    assert keys_from_env({"CLAUDE_CODE_OAUTH_TOKEN_1": "", "ANTHROPIC_API_KEY": "k"}) == []


async def test_the_first_key_under_both_ceilings_is_chosen() -> None:
    api = FakeAnthropic(used={"token-1": (0.9, 0.1), "token-2": (0.1, 0.95), "token-3": (0.2, 0.3)})
    pool = api.pool(pool_key(1, limit_5h=0.8), pool_key(2, limit_7d=0.9), pool_key(3))

    chosen = await pool.select()

    assert chosen is not None and chosen.index == 3
    probe = api.requests[0]
    assert probe.headers["authorization"] == "Bearer token-1"
    assert probe.headers["anthropic-beta"] == OAUTH_BETA and "x-api-key" not in probe.headers
    assert IDENTITY in probe.content.decode()


async def test_no_key_under_its_ceilings_is_no_key() -> None:
    api = FakeAnthropic(used={"token-1": (1.0, 0.0)})

    assert await api.pool(pool_key(1)).select() is None
    # A ceiling of zero turns a key off: it is not even probed.
    probes = len(api.requests)
    assert await api.pool(pool_key(1, limit_5h=0.0)).select() is None
    assert len(api.requests) == probes


async def test_a_probe_is_reused_for_the_cache_period() -> None:
    now = [0.0]
    api = FakeAnthropic()
    pool = api.pool(pool_key(1), clock=lambda: now[0])

    await pool.select()
    now[0] = 29.0
    await pool.select()
    assert len(api.requests) == 1

    now[0] = 31.0
    await pool.select()
    assert len(api.requests) == 2


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refused_token_leaves_the_pool_for_good(
    status: int, caplog: pytest.LogCaptureFixture
) -> None:
    now = [0.0]
    api = FakeAnthropic(probe_status={"token-1": status})
    pool = api.pool(pool_key(1), pool_key(2), clock=lambda: now[0])

    with caplog.at_level(logging.WARNING, logger="agent.credentials"):
        first = await pool.select()
    now[0] = 1000.0
    second = await pool.select()

    assert first is not None and second is not None and first.index == second.index == 2
    assert [r.headers["authorization"] for r in api.requests].count("Bearer token-1") == 1
    assert "token-1" not in caplog.text and "key 1" in caplog.text


async def test_a_rate_limited_key_is_skipped_for_one_cache_period() -> None:
    now = [0.0]
    api = FakeAnthropic()
    pool = api.pool(pool_key(1), pool_key(2), clock=lambda: now[0])
    first = await pool.select()
    assert first is not None and first.index == 1

    pool.cool_down(first)
    after = await pool.select()
    now[0] = 31.0
    later = await pool.select()

    assert after is not None and after.index == 2
    assert later is not None and later.index == 1


@pytest.mark.parametrize(
    "api", [FakeAnthropic(probe_status={"token-1": 529}), FakeAnthropic(headers=False)]
)
async def test_a_key_whose_usage_cannot_be_read_is_still_given(api: FakeAnthropic) -> None:
    """A passing probe failure is not a used-up quota: the call itself will say."""
    pool = api.pool(pool_key(1), pool_key(2))

    first = await pool.select()
    second = await pool.select()

    assert first is not None and second is not None and first.index == second.index == 1
    # Nothing was cached: the next selection probes again.
    assert len(api.probes()) == 2


async def test_a_rate_limited_probe_skips_the_key() -> None:
    api = FakeAnthropic(probe_status={"token-1": 429})
    chosen = await api.pool(pool_key(1), pool_key(2)).select()

    assert chosen is not None and chosen.index == 2
