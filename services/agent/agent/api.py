"""`POST /run` (called by `app` only, with the service key) streams the `ChatEvent`s of one turn
of a thread as server-sent events; `/healthz` and `/readyz` for the orchestrator."""

import asyncio
import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import anyio
from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import SecretStr
from pydantic_ai.exceptions import ModelHTTPError, ModelRequestRejectedError

from agent.db import open_database
from agent.graph import build_graph
from agent.kb import HttpKbClient, KbClient, KbUnavailable
from agent.llm import Llm, LlmUnavailable, Models, pool_from_env
from agent.logging_setup import configure_logging
from agent.nodes import Deps, State
from agent.settings import Settings
from agent.trace import Trace, Tracing
from hukuk_models import ErrorBody, ErrorCode, ErrorResponse, HealthResponse
from hukuk_models.chat import (
    AnswerEvent,
    ChatEvent,
    Clarification,
    ClarificationEvent,
    DoneEvent,
    ErrorEvent,
    MessageRequest,
    RunUsage,
)

logger = logging.getLogger("agent")

READYZ_TIMEOUT_SECONDS = 3
Graph = CompiledStateGraph[State, None, State, State]


class _Unauthorized(Exception):
    pass


class RunRequest(MessageRequest):
    """A turn of the conversation `thread_id` (the app's turn chain). `text` is the question;
    `mode` is only the presentation the user has open and does not change the run."""

    thread_id: str


def sse(event: Any) -> bytes:
    data = ChatEvent(event).model_dump_json()
    return f"event: {event.type}\ndata: {data}\n\n".encode()


def _error(status: int, code: ErrorCode) -> JSONResponse:
    body = ErrorResponse(error=ErrorBody(code=code))
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


# A provider error message is the provider's words about the request, bounded in length.
REJECTION_MESSAGE_CHARS = 500


def _rejection(exc: Exception) -> dict[str, Any]:
    """The status and the error message of a request the provider rejected (an HTTP 400 or
    422); the error body's message only, never the exception text, which carries the body."""
    if not isinstance(exc, ModelRequestRejectedError):
        return {}
    body = exc.body
    reported = body.get("error", body) if isinstance(body, dict) else None
    message = reported.get("message") if isinstance(reported, dict) else None
    if not isinstance(exc, ModelHTTPError) and message is None:
        # Raised before sending (Pydantic AI's own schema-limit check): no provider body.
        message = exc.message
    return {
        "provider_status": getattr(exc, "status_code", None),
        "provider_error": message[:REJECTION_MESSAGE_CHARS] if isinstance(message, str) else None,
    }


async def turn_events(graph: Graph, request: RunRequest, trace: Trace) -> AsyncIterator[Any]:
    """The events of one turn. An answer or a clarification ends the turn; `done` always does."""
    config: Any = {"configurable": {"thread_id": request.thread_id}}
    graph_input: Command[Any] | dict[str, Any]
    if request.text is not None:
        graph_input = {"question": request.text}
    else:
        answers = [a.model_dump(mode="json") for a in request.clarification_answers or []]
        graph_input = Command(resume={"answers": answers, "skip": request.skip})
    fields = {"trace_id": trace.trace_id, "thread_id": request.thread_id}
    try:
        stream: AsyncIterator[Any] = graph.astream(
            graph_input,  # type: ignore[arg-type]
            config,
            stream_mode=["custom", "updates"],
        )
        async for mode, chunk in stream:
            if mode == "custom":
                yield ChatEvent.model_validate(chunk).root
            elif "__interrupt__" in chunk:
                yield ClarificationEvent(
                    clarification=Clarification.model_validate(chunk["__interrupt__"][0].value)
                )
            elif "draft" in chunk:
                yield AnswerEvent.model_validate({"answer": chunk["draft"]["answer"]})
    except KbUnavailable:
        logger.error("knowledge base unavailable", extra={"fields": fields})
        yield ErrorEvent(code=ErrorCode.internal_error, params={"reason": "kb_unavailable"})
    except LlmUnavailable:
        logger.error("model quota exhausted", extra={"fields": fields})
        yield ErrorEvent(code=ErrorCode.internal_error, params={"reason": "model_quota"})
    except Exception as exc:
        # Provider exceptions may embed prompts or personal data. Log only their type, and for a
        # rejected request the provider's own error message, which says what it refused.
        logger.error(
            "run failed: %s",
            type(exc).__name__,
            extra={"fields": {**fields, **_rejection(exc)}},
        )
        yield ErrorEvent(code=ErrorCode.internal_error)
    logger.info(
        "run done",
        extra={
            "fields": {
                **fields,
                "input_tokens": trace.input_tokens,
                "output_tokens": trace.output_tokens,
                "cost": trace.cost,
                "seconds": round(trace.seconds, 3),
            }
        },
    )
    yield DoneEvent(
        trace_id=trace.trace_id,
        usage=RunUsage(
            models=list(dict.fromkeys(m for r in trace.records for m in r.models)),
            input_tokens=trace.input_tokens,
            output_tokens=trace.output_tokens,
            cost=trace.cost,
            latency_ms=int(trace.seconds * 1000),
        ),
    )


async def run_events(graph: Graph, tracing: Tracing, request: RunRequest) -> AsyncIterator[Any]:
    with tracing.run(request.thread_id) as trace:
        async for event in turn_events(graph, request, trace):
            yield event


def create_app(
    settings: Settings,
    *,
    models: Models | None = None,
    kb: KbClient | None = None,
) -> FastAPI:
    """The app. A test passes fake models and a fake KB client; `main.py` leaves them out and the
    lifespan builds the real ones from `settings`."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        configure_logging(settings.log_level)
        tracing = Tracing.from_settings(settings)
        client = kb or HttpKbClient(
            settings.app_base_url, settings.kb_service_key, settings.kb_timeout_seconds
        )
        llm = (
            Llm(models)
            if models
            else Llm(
                Models(settings.agent_model_fast, settings.agent_model_strong),
                pool_from_env(settings),
            )
        )
        async with open_database(settings.database_url) as db:
            app.state.db = db
            app.state.tracing = tracing
            app.state.graph = build_graph(Deps(llm=llm, kb=client), app.state.db.saver)
            # The level shows in the log itself: node records (`agent.trace`) are INFO lines.
            logger.info("agent started", extra={"fields": {"log_level": settings.log_level}})
            yield
        if isinstance(client, HttpKbClient):
            await client.aclose()
        tracing.shutdown()

    app = FastAPI(title="hukuk-agent agent", lifespan=lifespan)
    key: SecretStr = settings.agent_service_key

    async def require_service_key(x_service_key: Annotated[str | None, Header()] = None) -> None:
        if x_service_key is None or not hmac.compare_digest(
            x_service_key.encode(), key.get_secret_value().encode()
        ):
            raise _Unauthorized

    @app.exception_handler(_Unauthorized)
    async def unauthorized(request: Request, exc: Exception) -> JSONResponse:
        return _error(401, ErrorCode.unauthorized)

    # Bound graph work independently of the checkpoint pool. A disconnected downstream
    # cannot cancel a consumed resume; its terminal receipt is checkpointed for replay.
    slots = asyncio.Semaphore(4)
    threads: set[str] = set()

    @app.post("/run", dependencies=[Depends(require_service_key)], response_model=None)
    async def run(body: RunRequest, request: Request) -> StreamingResponse | JSONResponse:
        graph: Graph = request.app.state.graph
        if slots.locked() or body.thread_id in threads:
            return _error(503, ErrorCode.chat_unavailable)
        await slots.acquire()
        threads.add(body.thread_id)
        connection = None
        transferred = False
        try:
            if hasattr(request.app.state.db, "url"):
                from psycopg import AsyncConnection

                connection = await AsyncConnection.connect(
                    request.app.state.db.url, autocommit=True
                )
                cursor = await connection.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s, 20))", (body.thread_id,)
                )
                row = await cursor.fetchone()
                if not row or not row[0]:
                    return _error(503, ErrorCode.chat_unavailable)
            config: Any = {"configurable": {"thread_id": body.thread_id}}
            receipt_config: Any = {
                "configurable": {
                    "thread_id": "delivery:" + body.thread_id + ":" + str(body.request_id)
                }
            }
            snapshot = await graph.aget_state(config)
            receipt = (
                (await graph.aget_state(receipt_config)).values.get("delivery")
                if body.request_id
                else None
            )
            wire = body.model_dump(mode="json")
            if receipt:
                if receipt["body"] != wire or receipt["status"] != "completed":
                    # A process loss after consumption is deliberately not a second resume.
                    return _error(409, ErrorCode.clarification_not_pending)
            elif body.text is None and not any(task.interrupts for task in snapshot.tasks):
                return _error(409, ErrorCode.clarification_not_pending)
            if body.request_id and not receipt:
                await graph.aupdate_state(
                    receipt_config, {"delivery": {"body": wire, "status": "started"}}
                )

            queue: asyncio.Queue[bytes | None] = asyncio.Queue()

            async def produce() -> None:
                with anyio.CancelScope(shield=True):
                    try:
                        if receipt:
                            for event in receipt["events"]:
                                queue.put_nowait(sse(ChatEvent.model_validate(event).root))
                        else:
                            saved = []
                            async for event in run_events(graph, request.app.state.tracing, body):
                                saved.append(ChatEvent(event).model_dump(mode="json"))
                                # Persist the terminal receipt before delivering done.
                                if event.type == "done" and body.request_id:
                                    await graph.aupdate_state(
                                        receipt_config,
                                        {
                                            "delivery": {
                                                "body": wire,
                                                "status": "completed",
                                                "events": saved,
                                            }
                                        },
                                    )
                                queue.put_nowait(sse(event))
                    finally:
                        queue.put_nowait(None)

            async def stream() -> AsyncIterator[bytes]:
                while (event := await queue.get()) is not None:
                    yield event

            class DeliveryResponse(StreamingResponse):
                async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
                    try:
                        async with anyio.create_task_group() as group:
                            group.start_soon(produce)
                            await super().__call__(scope, receive, send)
                    finally:
                        with anyio.CancelScope(shield=True):
                            if connection:
                                await connection.close()
                        threads.discard(body.thread_id)
                        slots.release()

            response = DeliveryResponse(
                stream(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
            # Ownership of the lock and capacity passes to the stream generator.
            transferred = True
            return response
        finally:
            if not transferred:
                with anyio.CancelScope(shield=True):
                    if connection:
                        await connection.close()
                threads.discard(body.thread_id)
                slots.release()

    @app.get("/healthz")
    async def healthz() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/readyz")
    async def readyz(request: Request, response: Response) -> HealthResponse:
        try:
            async with asyncio.timeout(READYZ_TIMEOUT_SECONDS):
                await request.app.state.db.ping()
        except Exception as exc:
            logger.warning("readiness check failed: %r", exc)
            response.status_code = 503
            return HealthResponse(status="unavailable")
        return HealthResponse(status="ok")

    return app
