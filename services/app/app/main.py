import asyncio
import logging
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

from app.accounts import public_router as invite_router
from app.accounts import router as admin_users_router
from app.admin_acts import router as admin_acts_router
from app.auth import router as auth_router
from app.chat import open_store
from app.chat import router as fixture_chat_router
from app.chat_api import router as persistent_chat_router
from app.db import make_engine
from app.documents import router as documents_router
from app.errors import ERROR_RESPONSES
from app.errors import install as install_error_handlers
from app.feedback import router as admin_feedback_router
from app.files.api import router as files_router
from app.journal.api import router as journal_router
from app.logging_setup import configure_logging, request_id_var
from app.review import router as review_router
from app.review_statutes import router as review_statutes_router
from app.search import router as search_router
from app.settings import ChatRouteSettings, get_settings
from app.statutes import router as statutes_router
from app.waitlist import admin_router as admin_waitlist_router
from app.waitlist import router as waitlist_router
from hukuk_models import HealthResponse

logger = logging.getLogger("app")

READYZ_TIMEOUT_SECONDS = 3


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    app.state.engine = make_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    app.state.chat_store = open_store(settings)
    logger.info("app started (env=%s)", settings.env)
    # uvicorn reads this variable itself; here it is only checked.
    forwarded_empty = not os.environ.get("FORWARDED_ALLOW_IPS", "").strip()
    if settings.env != "dev" and forwarded_empty:
        logger.warning(
            "FORWARDED_ALLOW_IPS is empty: the per-IP login limit sees only the proxy address"
        )
        if settings.waitlist_open:
            logger.warning(
                "FORWARDED_ALLOW_IPS is empty and the waitlist is open: the waitlist per-IP limit "
                "is one shared counter for everyone (the web service makes the call)"
            )
    yield
    await app.state.engine.dispose()


async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    token = request_id_var.set(request_id)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["x-request-id"] = request_id
    return response


async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


async def readyz(request: Request, response: Response) -> HealthResponse:
    try:
        async with asyncio.timeout(READYZ_TIMEOUT_SECONDS):
            async with request.app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("readiness check failed: %r", exc)
        response.status_code = 503
        return HealthResponse(status="unavailable")
    return HealthResponse(status="ok")


def create_app(*, chat_backend: str | None = None) -> FastAPI:
    application = FastAPI(title="hukuk-agent", lifespan=lifespan, responses=ERROR_RESPONSES)
    install_error_handlers(application)
    for router in (
        auth_router,
        files_router,
        journal_router,
        review_router,
        review_statutes_router,
        statutes_router,
        admin_acts_router,
        documents_router,
        search_router,
        waitlist_router,
        admin_waitlist_router,
        admin_users_router,
        invite_router,
        admin_feedback_router,
    ):
        application.include_router(router)
    backend = chat_backend if chat_backend is not None else ChatRouteSettings().chat_backend
    application.include_router(
        fixture_chat_router if backend == "fixture" else persistent_chat_router
    )
    application.middleware("http")(request_id_middleware)
    application.get("/healthz")(healthz)
    application.get("/readyz")(readyz)
    return application


app = create_app()
