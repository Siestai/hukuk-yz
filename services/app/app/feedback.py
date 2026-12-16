"""The admin screen that reads the beta users' feedback (task 37).

Admin only (`require_role("admin")`); read only:

    GET /admin/feedback           the feedback with its sender, answer and question, newest first
    GET /admin/feedback/summary   the counts of the same filter

The export `GET /chat/feedback` (`app.chat_api`) is a different, older shape and does not change.

A page is one query: the feedback joins its sender and its answer turn, and the question before
the answer (the user's last text in the same conversation, earlier than the answer) is a correlated
subquery of that row. The order is `created_at desc, id desc`; `cursor` names the last row of the
previous page, so rows added meanwhile do not shift a page. The answer is read from the stored
payload as plain JSON, not through `Turn`: a payload older than the schema leaves the fields it
lacks empty instead of failing the page.

A stored `kind` outside the known set (the column is free text) reads as no kind; the summary
counts such a row in `total` only, like one with no kind.

The user's question can hold personal data (md. 31): only an admin reads it here.
"""

import base64
import binascii
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import ColumnElement, func, select, tuple_
from sqlalchemy.orm import aliased

from app.auth import Db, require_role
from app.errors import ApiError
from app.models.chat import ChatFeedback, ChatTurn
from app.models.user import AppUser
from app.review_common import Limit
from hukuk_models import ErrorCode
from hukuk_models.chat import (
    FEEDBACK_KINDS,
    FeedbackAdminItem,
    FeedbackAdminList,
    FeedbackKind,
    FeedbackKindCount,
    FeedbackRatingFilter,
    FeedbackSummary,
)


def _no_store(response: Response) -> None:
    """The feedback holds questions, e-mails and comments (md. 31): no cache keeps a copy."""
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/admin/feedback",
    tags=["feedback"],
    dependencies=[Depends(require_role("admin")), Depends(_no_store)],
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def feedback_filters(
    rating: FeedbackRatingFilter | None = None,
    kind: FeedbackKind | None = None,
    since: Annotated[datetime | None, Query(description="Created at or after")] = None,
    until: Annotated[datetime | None, Query(description="Created before")] = None,
) -> list[ColumnElement[bool]]:
    """The conditions of the filters the list and the summary share; a naive time is UTC."""
    conditions: list[ColumnElement[bool]] = []
    if rating == "none":
        conditions.append(ChatFeedback.rating.is_(None))
    elif rating is not None:
        conditions.append(ChatFeedback.rating == rating)
    if kind is not None:
        conditions.append(ChatFeedback.kind == kind)
    if since is not None:
        conditions.append(ChatFeedback.created_at >= _utc(since))
    if until is not None:
        conditions.append(ChatFeedback.created_at < _utc(until))
    return conditions


Filters = Annotated[list[ColumnElement[bool]], Depends(feedback_filters)]


def encode_cursor(created_at: datetime, feedback_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{feedback_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        stamp, _, ident = raw.partition("|")
        return _utc(datetime.fromisoformat(stamp)), uuid.UUID(ident)
    except (ValueError, binascii.Error):
        raise ApiError(422, ErrorCode.validation_error, {"fields": ["cursor"]}) from None


def _answer_texts(payload: Any, point_index: int | None) -> tuple[str | None, str | None]:
    """(headline, text of the point) of a stored turn; None where the payload has no such part."""
    answer = payload.get("answer") if isinstance(payload, dict) else None
    if not isinstance(answer, dict):
        return None, None
    headline = answer.get("headline")
    points = answer.get("points")
    point_text = None
    if point_index is not None and isinstance(points, list) and point_index < len(points):
        point = points[point_index]
        text = point.get("text") if isinstance(point, dict) else None
        point_text = text if isinstance(text, str) else None
    return (headline if isinstance(headline, str) else None), point_text


@router.get("")
async def list_feedback(
    db: Db,
    conditions: Filters,
    limit: Limit = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> FeedbackAdminList:
    earlier = aliased(ChatTurn)
    question = (
        select(earlier.payload["text"].astext)
        .where(
            earlier.conversation_id == ChatTurn.conversation_id,
            earlier.role == "user",
            earlier.created_at < ChatTurn.created_at,
            earlier.payload["text"].astext.is_not(None),
        )
        .order_by(earlier.created_at.desc(), earlier.id.desc())
        .limit(1)
        .correlate(ChatTurn)
        .scalar_subquery()
    )
    stmt = (
        select(ChatFeedback, AppUser.email, AppUser.display_name, ChatTurn, question.label("q"))
        .join(ChatTurn, ChatTurn.id == ChatFeedback.turn_id)
        .join(AppUser, AppUser.id == ChatFeedback.user_id)
        .where(*conditions)
        .order_by(ChatFeedback.created_at.desc(), ChatFeedback.id.desc())
        .limit(limit + 1)
    )
    if cursor is not None:
        stmt = stmt.where(
            tuple_(ChatFeedback.created_at, ChatFeedback.id) < tuple_(*decode_cursor(cursor))
        )
    rows = (await db.execute(stmt)).all()
    items = []
    for row in rows[:limit]:
        feedback, turn = row.ChatFeedback, row.ChatTurn
        headline, point_text = _answer_texts(turn.payload, feedback.point_index)
        items.append(
            FeedbackAdminItem(
                id=feedback.id,
                rating=feedback.rating,
                kind=feedback.kind if feedback.kind in FEEDBACK_KINDS else None,
                point_index=feedback.point_index,
                comment=feedback.comment,
                correction=feedback.correction,
                created_at=feedback.created_at,
                user_id=feedback.user_id,
                user_email=row.email,
                user_display_name=row.display_name,
                turn_id=turn.id,
                conversation_id=turn.conversation_id,
                mode=turn.mode,
                model=turn.model,
                turn_created_at=turn.created_at,
                answer_headline=headline,
                point_text=point_text,
                question_text=row.q,
            )
        )
    last = items[-1] if len(rows) > limit else None
    return FeedbackAdminList(
        items=items, next_cursor=encode_cursor(last.created_at, last.id) if last else None
    )


@router.get("/summary")
async def feedback_summary(db: Db, conditions: Filters) -> FeedbackSummary:
    counts = [func.count().filter(ChatFeedback.kind == kind).label(kind) for kind in FEEDBACK_KINDS]
    row = (
        await db.execute(
            select(
                func.count().label("total"),
                func.count().filter(ChatFeedback.rating == "up").label("up"),
                func.count().filter(ChatFeedback.rating == "down").label("down"),
                *counts,
            ).where(*conditions)
        )
    ).one()
    return FeedbackSummary(
        total=row.total,
        up=row.up,
        down=row.down,
        unrated=row.total - row.up - row.down,
        kinds=[FeedbackKindCount(kind=kind, count=row._mapping[kind]) for kind in FEEDBACK_KINDS],
    )
