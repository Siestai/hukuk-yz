"""The access log never carries the token of an invitation link (task 36)."""

import io
import logging
from collections.abc import Iterator

import pytest

from app.logging_setup import (
    INVITE_PATH_PREFIX,
    RedactInviteToken,
    configure_logging,
)

TOKEN = "Zk3-secret_token0123456789abcdefghijklmnopqrs"


def access_record(path: str, method: str = "GET") -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", method, path, "1.1", 200),
        None,
    )


def written(path: str, method: str = "GET") -> str:
    record = access_record(path, method)
    assert RedactInviteToken().filter(record)
    return record.getMessage()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_the_token_is_not_written(method: str) -> None:
    line = written(f"/auth/invite/{TOKEN}", method)
    assert TOKEN not in line
    assert f'"{method} {INVITE_PATH_PREFIX}[redacted] HTTP/1.1" 200' in line


def test_the_query_string_is_cut_too() -> None:
    line = written(f"/auth/invite/{TOKEN}?next=/x&t={TOKEN}")
    assert TOKEN not in line
    assert "?" not in line.split("HTTP")[0].split('"GET ')[1]


@pytest.mark.parametrize(
    "path",
    ["/health", "/admin/users?limit=5", "/auth/login", "/auth/inviteX/abc", "/auth/invite"],
)
def test_other_paths_stay_as_they_are(path: str) -> None:
    assert f'"GET {path} HTTP/1.1"' in written(path)


def test_a_record_of_another_shape_passes_untouched() -> None:
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "plain", None, None)
    assert RedactInviteToken().filter(record)
    assert record.getMessage() == "plain"


@pytest.fixture
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    access = logging.getLogger("uvicorn.access")
    saved = (root.handlers[:], root.level, access.level, access.disabled)
    # An earlier test may have started uvicorn (`log_level="warning"`), which leaves the
    # access logger at WARNING; start from the state a fresh process has.
    access.setLevel(logging.NOTSET)
    access.disabled = False
    yield
    root.handlers, root.level = saved[0], saved[1]
    access.setLevel(saved[2])
    access.disabled = saved[3]


def test_configured_logging_redacts_the_real_access_logger(
    restore_logging: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    configure_logging("INFO")
    configure_logging("INFO")  # a second call adds no second filter
    logger = logging.getLogger("uvicorn.access")
    assert sum(isinstance(f, RedactInviteToken) for f in logger.filters) == 1
    logger.info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "POST", f"/auth/invite/{TOKEN}", "1.1", 404
    )
    logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", "/health", "1.1", 200)
    text = out.getvalue()
    assert TOKEN not in text
    assert "/auth/invite/[redacted]" in text
    assert "GET /health HTTP/1.1" in text
