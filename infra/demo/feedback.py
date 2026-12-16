"""Feedback for the demo database (SYNTHETIC; see README.md).

Run inside the `app` container (`make demo-data` does): `python /demo/feedback.py`. It writes one
demo user (no usable password: nobody logs in as them), one conversation with two questions and
their answers, and three feedback rows on those answers: a down with a kind, a wrong point and a
correction; an up; and an unrated one with a kind and a long comment. The admin feedback screen
(task 37) shows them. The ids are fixed, so running it again does nothing. One transaction."""

import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta

from app.auth import UNUSABLE_PASSWORD_HASH
from app.db import make_engine, make_session_factory
from app.models.chat import ChatConversation, ChatFeedback, ChatTurn
from app.models.user import AppUser, UserRole
from app.settings import get_settings

USER_ID = uuid.UUID("fb000000-0000-4000-8000-000000000001")
CONVERSATION_ID = uuid.UUID("fb000000-0000-4000-8000-000000000002")
T0 = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)


def uid(n: int) -> uuid.UUID:
    return uuid.UUID(f"fb000000-0000-4000-8000-{n:012d}")


QUESTIONS = [
    "Demo soru bir: kıdem tazminatı şartları nelerdir?",
    "Demo soru iki: ihbar süresi kaç hafta?",
]
ANSWERS = [
    ("Demo cevap bir", ["Demo nokta A", "Demo nokta B"]),
    ("Demo cevap iki", ["Demo nokta C"]),
]
LONG_COMMENT = "Demo uzun yorum, satır sonuna kadar taşmamalı. " * 14
# (answer, rating, kind, point_index, comment, correction)
FEEDBACK = [
    (
        0,
        "down",
        "wrong_source",
        1,
        "Demo yorum: kaynak yanlış görünüyor.",
        "Demo doğrusu: 4857 m. 17.",
    ),
    (1, "up", None, None, "", ""),
    (1, None, "unclear", None, LONG_COMMENT, ""),
]


async def main() -> int:
    engine = make_engine(get_settings().database_url)
    factory = make_session_factory(engine)
    try:
        async with factory() as db:
            if await db.get(AppUser, USER_ID) is not None:
                print("demo feedback is already there")
                return 0
            db.add(
                AppUser(
                    id=USER_ID,
                    email="demo-feedback@example.test",
                    display_name="Demo Kullanıcı",
                    role=UserRole.user,
                    password_hash=UNUSABLE_PASSWORD_HASH,
                )
            )
            await db.flush()
            db.add(
                ChatConversation(
                    id=CONVERSATION_ID, user_id=USER_ID, title="Demo", created_at=T0, updated_at=T0
                )
            )
            await db.flush()
            answers = []
            for n, (question, (headline, points)) in enumerate(
                zip(QUESTIONS, ANSWERS, strict=True)
            ):
                at = T0 + timedelta(minutes=10 * n)
                payload = {
                    "answer": {"headline": headline, "points": [{"text": p} for p in points]}
                }
                db.add_all(
                    [
                        ChatTurn(
                            id=uid(10 + n),
                            conversation_id=CONVERSATION_ID,
                            role="user",
                            payload={"text": question},
                            mode="short",
                            created_at=at,
                        ),
                        ChatTurn(
                            id=uid(20 + n),
                            conversation_id=CONVERSATION_ID,
                            role="assistant",
                            payload=payload,
                            mode="detailed",
                            model="demo-model",
                            created_at=at + timedelta(minutes=1),
                        ),
                    ]
                )
                answers.append(uid(20 + n))
            await db.flush()
            for n, (answer, rating, kind, point, comment, correction) in enumerate(FEEDBACK):
                db.add(
                    ChatFeedback(
                        id=uid(30 + n),
                        turn_id=answers[answer],
                        user_id=USER_ID,
                        rating=rating,
                        point_index=point,
                        kind=kind,
                        comment=comment,
                        correction=correction,
                        created_at=T0 + timedelta(hours=1 + n),
                    )
                )
            await db.commit()
            print(f"demo feedback: {len(FEEDBACK)} rows")
            return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
