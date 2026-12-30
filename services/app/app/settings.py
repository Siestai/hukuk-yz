from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.db import DEFAULT_MAX_OVERFLOW, DEFAULT_POOL_SIZE

REPO_ROOT = Path(__file__).resolve().parents[3]
MIN_SERVICE_KEY_LENGTH = 16
# The confidence bands an unreviewed source may be read in (decision K1; `low` too in the test
# phase, 2026-12-30). Which of them are read is this setting alone: nothing else filters by band.
TestBand = Literal["high", "medium", "low"]


class Settings(BaseSettings):
    """Configuration read from environment variables only (no dotenv file). An empty variable
    counts as unset."""

    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    database_url: str
    # The app's connection pool (`db.make_engine`): a grouped /kb/search uses 5 connections at once.
    db_pool_size: int = Field(default=DEFAULT_POOL_SIZE, ge=1)
    db_max_overflow: int = Field(default=DEFAULT_MAX_OVERFLOW, ge=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    env: str = "dev"
    session_ttl_hours: int = 12
    # False only for plain-http dev; the cookie is then sent without the Secure flag.
    cookie_secure: bool = True
    # Login rate limit (task 10a): failed attempts inside the window that block further logins.
    login_max_fails_per_email: int = 5
    login_max_fails_per_ip: int = 20
    login_window_minutes: int = 15
    # Where `ingest_file.path` is relative to (the Drive copy, `data/drive`); the decision PDFs
    # are served from here. Unset: the file endpoint answers 404.
    archive_root: Path | None = None
    # Largest decision PDF served; bigger files answer 404 (the file is read into memory).
    archive_max_file_bytes: int = 50 * 1024 * 1024

    # The file store of uploaded documents (task 12). Unset: the upload endpoints answer 503
    # and the worker does not scan.
    file_store_root: Path | None = None
    file_max_bytes: int = 50 * 1024 * 1024

    # The language-model fallback of the upload detection (task 13a). The provider is "none" until
    # Orhan decides on provider and region (docs/architecture.md); the key is a secret and the base
    # URL is how a region is chosen. Without a key the step is skipped, silently.
    file_detect_llm_provider: Literal["anthropic", "none"] = "none"
    file_detect_llm_model: str = "claude-haiku-4-5-20251001"
    file_detect_llm_api_key: SecretStr | None = None
    file_detect_llm_base_url: str = "https://api.anthropic.com"
    file_detect_llm_timeout_seconds: float = 30.0

    # The weekly journal scan (task 20): the least pause between two requests to the journal's site.
    # 0 only in tests.
    journal_scan_delay_seconds: float = 2.0

    # Test sources (decision K1, 2026-11-22): the confidence bands in which a record no reviewer
    # has approved yet is searched and read, comma separated ("high,medium" in the closed test);
    # such a record carries the "analyzed" status and its band. Empty: approved sources only,
    # which is what a public service runs with. `low` is refused.
    kb_test_source_bands: Annotated[tuple[TestBand, ...], NoDecode] = ()
    # Embeddings of the search index and of the query. Without a key the indexing command stops
    # and /kb/search falls back to full-text search only.
    openai_api_key: SecretStr | None = None
    embedding_model: str = "text-embedding-3-large"

    # Chat: "agent" persists turns and calls the graph over HTTP; "fixture" keeps the
    # in-memory UI scenarios. "none" disables conversation creation and model requests.
    chat_backend: Literal["fixture", "agent", "none"] = "none"
    # Where the fixture backend reads its cases from; unset: `eval/fixtures` of the checkout.
    agent_base_url: str = "http://agent:8000"
    agent_service_key: SecretStr | None = None
    kb_service_key: SecretStr | None = None
    chat_daily_limit: int = 20
    # Version of the terms and the privacy notice shown at the first login (task 32). A user who
    # accepted another version (or none) must accept again; change it with the texts.
    terms_version: str = "2026-12-taslak-1"
    agent_timeout_seconds: float = 180.0
    # The waitlist form of the landing page (task 34). Off until the privacy notice is approved:
    # `POST /waitlist` answers 403 `waitlist_closed` and the page shows a "soon" note. Opening it
    # needs `WAITLIST_IP_SECRET`, the key of the IP hash (the IP itself is never stored).
    waitlist_open: bool = False
    waitlist_ip_secret: SecretStr | None = None
    # New entries one IP hash may make per rolling hour.
    waitlist_max_per_ip_hour: int = Field(default=5, ge=1)
    # Invitations (task 36): an admin opens an account and hands the link on. `WEB_BASE_URL` is the
    # address of the chat web app (`https://host`, no path); unset, the API returns the bare path
    # `/davet/<token>` and the dashboard warns. A link lives `INVITE_TTL_DAYS` days.
    web_base_url: str | None = None
    invite_ttl_days: int = Field(default=7, ge=1)
    chat_fixtures_dir: Path | None = None
    # Pause between the stream events of the fixture backend, so that a UI shows its live steps.
    chat_fixture_step_delay_seconds: float = 0.0

    @field_validator("kb_test_source_bands", mode="before")
    @classmethod
    def _band_list(cls, value: Any) -> Any:
        bands = value.split(",") if isinstance(value, str) else value
        cleaned = dict.fromkeys(band.strip().lower() for band in bands)
        if not cleaned.keys() <= {"high", "medium", "low"}:
            raise ValueError(
                'KB_TEST_SOURCE_BANDS takes "high", "medium" and "low", comma separated'
            )
        return tuple(cleaned)

    @field_validator("web_base_url")
    @classmethod
    def _base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = value.strip().rstrip("/")
        if not url.startswith(("http://", "https://")) or "?" in url or "#" in url:
            raise ValueError("WEB_BASE_URL must be an http(s) address such as https://host")
        if urlparse(url).path not in ("", "/"):
            raise ValueError("WEB_BASE_URL must have no path: https://host, not https://host/x")
        return url

    @field_validator("agent_service_key", "kb_service_key", "waitlist_ip_secret")
    @classmethod
    def _real_key(cls, key: SecretStr | None, info: ValidationInfo) -> SecretStr | None:
        if key is None:
            return key
        value = key.get_secret_value()
        if len(value) < MIN_SERVICE_KEY_LENGTH or value.lower().startswith("change"):
            raise ValueError(
                f"{(info.field_name or '').upper()} must be a real secret of at least "
                f"{MIN_SERVICE_KEY_LENGTH} characters, not a placeholder"
            )
        return key

    @model_validator(mode="after")
    def _waitlist_needs_its_secret(self) -> "Settings":
        if self.waitlist_open and self.waitlist_ip_secret is None:
            raise ValueError("WAITLIST_OPEN needs WAITLIST_IP_SECRET: the key of the IP hash")
        return self

    @model_validator(mode="after")
    def _secure_cookie_needs_https_links(self) -> "Settings":
        if self.cookie_secure and self.web_base_url and self.web_base_url.startswith("http://"):
            raise ValueError(
                "WEB_BASE_URL is http:// while COOKIE_SECURE is on: an invitation link must be "
                "https (set COOKIE_SECURE=false only for local development over http)"
            )
        return self

    @field_validator("archive_root", "file_store_root", "chat_fixtures_dir")
    @classmethod
    def _absolute_root(cls, value: Path | None, info: ValidationInfo) -> Path | None:
        if value is not None and not value.is_absolute():
            raise ValueError(f"{(info.field_name or '').upper()} must be an absolute path")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


class ChatRouteSettings(BaseSettings):
    """The chat backend alone, read when the app is built. Kept apart from `Settings` so that
    building the app (and its OpenAPI schema) needs no DATABASE_URL. Same variable and values
    as `Settings.chat_backend`."""

    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    chat_backend: Literal["fixture", "agent", "none"] = "none"


class VerifySettings(BaseSettings):
    """Official-source verification (task 06). Kept apart from `Settings` so that a run on a
    machine without a database (`--keys`) needs no DATABASE_URL. An empty variable counts as
    unset."""

    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    # Optional outbound proxy per source, e.g. VERIFY_PROXY_YARGITAY=http://host:3128; none by
    # default. The source names are the ones of `--court`'s sources: yargitay, emsal (BAM), aym,
    # danistay.
    verify_proxy_yargitay: str | None = None
    verify_proxy_emsal: str | None = None
    verify_proxy_aym: str | None = None
    verify_proxy_danistay: str | None = None
    verify_min_interval_seconds: float = 12.0
    # Goes into the User-Agent so the sites can reach us (task 06 §8); required for live runs.
    verify_contact: str | None = None
    # The raw official answers (gitignored `data/`); absolute, so the run's cwd does not matter.
    verify_cache_dir: Path = REPO_ROOT / "data" / "official"

    @field_validator("verify_cache_dir")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError("VERIFY_CACHE_DIR must be an absolute path")
        return value


@lru_cache
def get_verify_settings() -> VerifySettings:
    return VerifySettings()
