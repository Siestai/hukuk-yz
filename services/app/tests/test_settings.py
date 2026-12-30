from pathlib import Path

import pytest
from pydantic import ValidationError

from app.settings import REPO_ROOT, ChatRouteSettings, Settings, VerifySettings


def test_the_cache_dir_defaults_to_the_gitignored_data_dir_whatever_the_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("VERIFY_CACHE_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    assert VerifySettings().verify_cache_dir == REPO_ROOT / "data" / "official"
    assert (REPO_ROOT / "services").is_dir()


def test_a_relative_cache_dir_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERIFY_CACHE_DIR", "data/official")
    with pytest.raises(ValidationError, match="absolute"):
        VerifySettings()


def test_empty_env_values_count_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv("ARCHIVE_ROOT", "")
    monkeypatch.setenv("LOGIN_WINDOW_MINUTES", "")
    settings = Settings()
    assert settings.archive_root is None
    assert settings.login_window_minutes == 15


def test_the_llm_detection_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("FILE_DETECT_LLM_PROVIDER", "FILE_DETECT_LLM_MODEL", "FILE_DETECT_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    settings = Settings()
    assert settings.file_detect_llm_provider == "none"
    assert settings.file_detect_llm_api_key is None
    assert settings.file_detect_llm_model.startswith("claude-haiku")
    monkeypatch.setenv("FILE_DETECT_LLM_API_KEY", "secret-key")
    assert "secret-key" not in repr(Settings())


def test_search_settings_default_to_the_public_safe_values(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("KB_TEST_SOURCE_BANDS", "OPENAI_API_KEY", "EMBEDDING_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    settings = Settings()
    assert settings.kb_test_source_bands == ()
    assert settings.openai_api_key is None
    assert settings.embedding_model == "text-embedding-3-large"
    monkeypatch.setenv("KB_TEST_SOURCE_BANDS", "")
    assert Settings().kb_test_source_bands == ()


@pytest.mark.parametrize(
    ("raw", "bands"),
    [
        ("high,medium", ("high", "medium")),
        (" Medium , high,high ", ("medium", "high")),
        ("high,medium,low", ("high", "medium", "low")),
        ("LOW", ("low",)),
    ],
)
def test_the_test_source_bands_are_a_comma_separated_list(
    monkeypatch: pytest.MonkeyPatch, raw: str, bands: tuple[str, ...]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv("KB_TEST_SOURCE_BANDS", raw)
    assert Settings().kb_test_source_bands == bands


@pytest.mark.parametrize("raw", ["all", "true", "high;medium", "high,none"])
def test_an_unknown_band_is_refused_as_a_test_source(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv("KB_TEST_SOURCE_BANDS", raw)
    with pytest.raises(ValidationError, match="KB_TEST_SOURCE_BANDS"):
        Settings()


def test_the_retired_unreviewed_switch_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KB_TEST_SOURCE_BANDS", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv("KB_SEARCH_INCLUDE_UNREVIEWED", "true")
    assert Settings().kb_test_source_bands == ()


@pytest.mark.parametrize("name", ["AGENT_SERVICE_KEY", "KB_SERVICE_KEY"])
@pytest.mark.parametrize("value", ["short-key", "change-me-change-me-please"])
def test_a_short_or_placeholder_service_key_is_refused(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name):
        Settings()
    monkeypatch.setenv(name, "a-real-secret-of-sufficient-length")
    assert Settings().model_dump()[name.lower()].get_secret_value().startswith("a-real")


def test_the_chat_route_backend_needs_no_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CHAT_BACKEND", raising=False)
    assert ChatRouteSettings().chat_backend == "none"
    monkeypatch.setenv("CHAT_BACKEND", "fixture")
    assert ChatRouteSettings().chat_backend == "fixture"


async def test_the_pool_settings_reach_the_app_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A grouped /kb/search holds 5 sessions at once (task 27c): the pool is set, not SQLAlchemy's
    default, and `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` reach the engine the app opens."""
    from fastapi import FastAPI

    from app.db import DEFAULT_MAX_OVERFLOW, DEFAULT_POOL_SIZE
    from app.main import lifespan
    from app.settings import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")
    monkeypatch.delenv("DB_POOL_SIZE", raising=False)
    monkeypatch.delenv("DB_MAX_OVERFLOW", raising=False)
    assert (Settings().db_pool_size, Settings().db_max_overflow) == (10, 20)
    assert (DEFAULT_POOL_SIZE, DEFAULT_MAX_OVERFLOW) == (10, 20)

    monkeypatch.setenv("DB_POOL_SIZE", "7")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "3")
    get_settings.cache_clear()
    app = FastAPI()
    try:
        async with lifespan(app):
            pool = app.state.engine.pool
            assert (pool.size(), pool._max_overflow) == (7, 3)
    finally:
        get_settings.cache_clear()


def test_a_pool_of_no_connection_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    monkeypatch.setenv("DB_POOL_SIZE", "0")
    with pytest.raises(ValidationError, match="db_pool_size"):
        Settings()


def test_the_daily_question_limit_defaults_to_20(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHAT_DAILY_LIMIT", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    assert Settings().chat_daily_limit == 20


def test_the_waitlist_is_closed_by_default_and_opening_it_needs_its_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("WAITLIST_OPEN", "WAITLIST_IP_SECRET", "WAITLIST_MAX_PER_IP_HOUR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused")
    settings = Settings()
    assert settings.waitlist_open is False
    assert settings.waitlist_ip_secret is None
    assert settings.waitlist_max_per_ip_hour == 5
    monkeypatch.setenv("WAITLIST_OPEN", "true")
    with pytest.raises(ValidationError, match="WAITLIST_IP_SECRET"):
        Settings()
    monkeypatch.setenv("WAITLIST_IP_SECRET", "change-me")
    with pytest.raises(ValidationError, match="real secret"):
        Settings()
    monkeypatch.setenv("WAITLIST_IP_SECRET", "a-real-secret-0123456789")
    settings = Settings()
    assert settings.waitlist_open is True
    assert "a-real-secret" not in repr(settings)


@pytest.mark.parametrize(
    ("env", "waitlist_open", "forwarded", "warned"),
    [
        ("production", True, "", True),
        ("production", False, "", False),
        ("production", True, "10.0.0.0/8", False),
        ("dev", True, "", False),
    ],
)
async def test_an_open_waitlist_without_forwarded_ips_warns(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    env: str,
    waitlist_open: bool,
    forwarded: str,
    warned: bool,
) -> None:
    from fastapi import FastAPI

    from app.main import lifespan
    from app.settings import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", forwarded)
    monkeypatch.setenv("WAITLIST_OPEN", str(waitlist_open).lower())
    monkeypatch.setenv("WAITLIST_IP_SECRET", "waitlist-test-secret-0123456789")
    # configure_logging swaps the root handlers, which would drop caplog's.
    monkeypatch.setattr("app.main.configure_logging", lambda level: None)
    get_settings.cache_clear()
    app = FastAPI()
    try:
        with caplog.at_level("WARNING"):
            async with lifespan(app):
                pass
    finally:
        get_settings.cache_clear()
    assert ("the waitlist is open" in caplog.text) is warned


@pytest.mark.parametrize("url", ["https://host/chat", "https://host/a/b/", "http://host:3000/x"])
def test_web_base_url_takes_no_path(url: str) -> None:
    with pytest.raises(ValueError, match="no path"):
        Settings(
            database_url="postgresql+asyncpg://x/y",
            terms_version="v1",
            web_base_url=url,
            cookie_secure=False,
        )


@pytest.mark.parametrize(
    ("given", "kept"),
    [("https://host/", "https://host"), ("https://host:8443", "https://host:8443")],
)
def test_web_base_url_keeps_the_origin(given: str, kept: str) -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://x/y", terms_version="v1", web_base_url=given
    )
    assert settings.web_base_url == kept


def test_a_secure_cookie_refuses_an_http_link_base() -> None:
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(
            database_url="postgresql+asyncpg://x/y", terms_version="v1", web_base_url="http://host"
        )
    Settings(
        database_url="postgresql+asyncpg://x/y",
        terms_version="v1",
        web_base_url="http://host",
        cookie_secure=False,
    )
