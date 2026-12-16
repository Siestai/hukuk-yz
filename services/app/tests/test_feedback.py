"""The admin feedback screen API (task 37). The database tests are skipped when DATABASE_URL is
unset; CI sets it."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import hash_password
from app.db import make_engine
from app.main import app
from app.models.chat import ChatConversation, ChatFeedback, ChatTurn
from app.models.user import AppUser, UserRole
from app.settings import Settings, get_settings

PASSWORD = "correct horse battery"
Factory = async_sessionmaker[AsyncSession]
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
ANSWER = {"answer": {"headline": "Kıdem tazminatı hak edilir", "points": [{"text": "Nokta A"}]}}


def uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


@pytest.fixture
async def feedback_factory(kb_factory: Factory) -> AsyncIterator[Factory]:
    """`kb_factory` (users emptied around the test) plus empty chat tables."""

    async def clean() -> None:
        async with kb_factory() as session:
            await session.execute(
                text("TRUNCATE chat_feedback, chat_turn, chat_conversation CASCADE")
            )
            await session.commit()

    await clean()
    yield kb_factory
    await clean()


@pytest.fixture
async def client(database_url: str, feedback_factory: Factory) -> AsyncIterator[httpx.AsyncClient]:
    app.state.engine = make_engine(database_url)
    app.dependency_overrides[get_settings] = lambda: Settings(database_url=database_url)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        await app.state.engine.dispose()


async def login(client: httpx.AsyncClient, factory: Factory, role: UserRole) -> dict[str, str]:
    async with factory() as session:
        session.add(
            AppUser(
                id=uid(900 + len(role.value)),
                email=f"{role.value}@x.test",
                display_name=role.value,
                role=role,
                password_hash=hash_password(PASSWORD),
            )
        )
        await session.commit()
    response = await client.post(
        "/auth/login", json={"email": f"{role.value}@x.test", "password": PASSWORD}
    )
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def add_author(factory: Factory) -> uuid.UUID:
    async with factory() as session:
        session.add(
            AppUser(
                id=uid(1),
                email="ayse@x.test",
                display_name="Ayşe Yılmaz",
                role=UserRole.user,
                password_hash="x",
            )
        )
        await session.commit()
    return uid(1)


async def add_conversation(factory: Factory, author: uuid.UUID, n: int = 1) -> uuid.UUID:
    async with factory() as session:
        session.add(
            ChatConversation(
                id=uid(100 + n), user_id=author, title="t", created_at=T0, updated_at=T0
            )
        )
        await session.commit()
    return uid(100 + n)


async def add_turn(
    factory: Factory,
    conversation: uuid.UUID,
    n: int,
    minutes: int,
    role: str = "assistant",
    payload: dict[str, Any] | None = None,
    **values: Any,
) -> uuid.UUID:
    async with factory() as session:
        session.add(
            ChatTurn(
                id=uid(n),
                conversation_id=conversation,
                role=role,
                payload=ANSWER if payload is None else payload,
                mode="short",
                created_at=T0 + timedelta(minutes=minutes),
                **values,
            )
        )
        await session.commit()
    return uid(n)


async def add_feedback(
    factory: Factory, turn: uuid.UUID, author: uuid.UUID, n: int, minutes: int, **values: Any
) -> uuid.UUID:
    async with factory() as session:
        session.add(
            ChatFeedback(
                **{
                    "id": uid(n),
                    "turn_id": turn,
                    "user_id": author,
                    "rating": "down",
                    "point_index": None,
                    "kind": None,
                    "comment": "",
                    "correction": "",
                    "created_at": T0 + timedelta(minutes=minutes),
                    **values,
                }
            )
        )
        await session.commit()
    return uid(n)


@pytest.fixture
async def admin(client: httpx.AsyncClient, feedback_factory: Factory) -> dict[str, str]:
    return await login(client, feedback_factory, UserRole.admin)


@pytest.fixture
async def answered(feedback_factory: Factory) -> tuple[uuid.UUID, uuid.UUID]:
    """An author and an assistant turn (after a user question) to hang feedback on."""
    author = await add_author(feedback_factory)
    conversation = await add_conversation(feedback_factory, author)
    await add_turn(
        feedback_factory, conversation, 200, 0, role="user", payload={"text": "Soru bir?"}
    )
    return author, await add_turn(feedback_factory, conversation, 201, 1)


def ids(body: dict[str, Any]) -> list[uuid.UUID]:
    return [uuid.UUID(item["id"]) for item in body["items"]]


# --- the role gate ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/admin/feedback", "/admin/feedback/summary"])
async def test_only_an_admin_reads_the_feedback(
    client: httpx.AsyncClient, feedback_factory: Factory, path: str
) -> None:
    assert (await client.get(path)).status_code == 401
    for role in (UserRole.reviewer, UserRole.user):
        headers = await login(client, feedback_factory, role)
        response = await client.get(path, headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


# --- the page --------------------------------------------------------------------------------


async def test_a_row_carries_the_sender_the_answer_and_the_question(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    await add_feedback(
        feedback_factory,
        turn,
        author,
        1,
        5,
        kind="wrong_source",
        comment="Kaynak yanlış",
        correction="Doğrusu 4857/17",
        point_index=0,
    )
    body = (await client.get("/admin/feedback", headers=admin)).json()
    assert body["next_cursor"] is None
    assert body["items"] == [
        {
            "id": str(uid(1)),
            "rating": "down",
            "kind": "wrong_source",
            "point_index": 0,
            "comment": "Kaynak yanlış",
            "correction": "Doğrusu 4857/17",
            "created_at": "2026-12-01T09:05:00Z",
            "user_id": str(author),
            "user_email": "ayse@x.test",
            "user_display_name": "Ayşe Yılmaz",
            "turn_id": str(turn),
            "conversation_id": str(uid(101)),
            "mode": "short",
            "model": None,
            "turn_created_at": "2026-12-01T09:01:00Z",
            "answer_headline": "Kıdem tazminatı hak edilir",
            "point_text": "Nokta A",
            "question_text": "Soru bir?",
        }
    ]


async def test_the_question_is_the_one_before_that_answer(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, first_answer = answered
    conversation = uid(101)
    other = await add_conversation(feedback_factory, author, 2)
    await add_turn(feedback_factory, other, 300, 0, role="user", payload={"text": "Başka sohbet"})
    # A clarification answer has no text: the question stays the text before it.
    await add_turn(
        feedback_factory,
        conversation,
        202,
        2,
        role="user",
        payload={"clarification_answers": []},
    )
    await add_turn(
        feedback_factory, conversation, 203, 3, role="user", payload={"text": "Soru iki?"}
    )
    second_answer = await add_turn(feedback_factory, conversation, 204, 4)
    clarified = await add_turn(feedback_factory, conversation, 205, 5)
    await add_feedback(feedback_factory, first_answer, author, 1, 10)
    await add_feedback(feedback_factory, second_answer, author, 2, 11)
    await add_feedback(feedback_factory, clarified, author, 3, 12)
    items = (await client.get("/admin/feedback", headers=admin)).json()["items"]
    assert [(i["id"], i["question_text"]) for i in items] == [
        (str(uid(3)), "Soru iki?"),
        (str(uid(2)), "Soru iki?"),
        (str(uid(1)), "Soru bir?"),
    ]


async def test_no_question_before_the_answer_leaves_it_empty(
    client: httpx.AsyncClient, feedback_factory: Factory, admin: dict[str, str]
) -> None:
    author = await add_author(feedback_factory)
    conversation = await add_conversation(feedback_factory, author)
    turn = await add_turn(feedback_factory, conversation, 201, 1)
    await add_feedback(feedback_factory, turn, author, 1, 5)
    item = (await client.get("/admin/feedback", headers=admin)).json()["items"][0]
    assert item["question_text"] is None


async def test_the_point_text_is_the_point_the_feedback_names(
    client: httpx.AsyncClient, feedback_factory: Factory, admin: dict[str, str]
) -> None:
    author = await add_author(feedback_factory)
    conversation = await add_conversation(feedback_factory, author)
    turn = await add_turn(
        feedback_factory,
        conversation,
        201,
        1,
        payload={"answer": {"headline": "H", "points": [{"text": "Sıfır"}, {"text": "Bir"}]}},
    )
    await add_feedback(feedback_factory, turn, author, 1, 5, point_index=1)
    await add_feedback(feedback_factory, turn, author, 2, 6, point_index=None)
    await add_feedback(feedback_factory, turn, author, 3, 7, point_index=5)
    items = (await client.get("/admin/feedback", headers=admin)).json()["items"]
    assert [i["point_text"] for i in items] == [None, None, "Bir"]


@pytest.mark.parametrize(
    ("payload", "headline"),
    [
        ({"error": {"code": "agent_unavailable"}}, None),
        ({"legacy": "shape"}, None),
        ({"answer": "not an object"}, None),
        ({"answer": {"headline": 5, "points": "not a list"}}, None),
        ({"answer": {"points": [None]}}, None),
        ({"answer": {"headline": "H", "points": [{"body": "no text"}]}}, "H"),
    ],
)
async def test_a_stored_payload_the_schema_no_longer_fits_does_not_fail_the_page(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
    payload: dict[str, Any],
    headline: str | None,
) -> None:
    author, _ = answered
    old = await add_turn(feedback_factory, uid(101), 210, 6, payload=payload)
    await add_feedback(feedback_factory, old, author, 1, 7, point_index=0, comment="Eski")
    response = await client.get("/admin/feedback", headers=admin)
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["comment"] == "Eski"
    assert item["point_text"] is None
    assert item["answer_headline"] == headline
    assert item["question_text"] == "Soru bir?"


async def test_a_page_is_one_query_however_many_rows(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    for n in range(1, 8):
        await add_feedback(feedback_factory, turn, author, n, n)
    statements: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        statements.append(statement)

    async def count(limit: int) -> int:
        statements.clear()
        sync_engine = app.state.engine.sync_engine
        event.listen(sync_engine, "before_cursor_execute", record)
        try:
            response = await client.get(f"/admin/feedback?limit={limit}", headers=admin)
        finally:
            event.remove(sync_engine, "before_cursor_execute", record)
        assert len(response.json()["items"]) == limit
        return len(statements)

    # All the statements of the request, the auth lookups included, not only the `chat_` ones:
    # a lazy load of the sender (`app_user`) or the turn per row would add one each, and the
    # seven rows would then cost more statements than the one.
    await count(1)  # warm-up: the first request of a session can cost more statements
    one, seven = await count(1), await count(7)
    assert seven == one
    assert len([s for s in statements if "chat_feedback" in s]) == 1


@pytest.mark.parametrize("path", ["/admin/feedback", "/admin/feedback/summary"])
async def test_the_feedback_is_never_cached(
    client: httpx.AsyncClient, admin: dict[str, str], path: str
) -> None:
    response = await client.get(path, headers=admin)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"


async def test_an_unknown_stored_kind_reads_as_no_kind(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    await add_feedback(feedback_factory, turn, author, 1, 5, kind="legacy_kind")
    await add_feedback(feedback_factory, turn, author, 2, 6, kind="missing")
    response = await client.get("/admin/feedback", headers=admin)
    assert response.status_code == 200
    assert [i["kind"] for i in response.json()["items"]] == ["missing", None]
    summary = (await client.get("/admin/feedback/summary", headers=admin)).json()
    assert summary["total"] == 2
    assert sum(k["count"] for k in summary["kinds"]) == 1  # the unknown one is in `total` only


# --- order, pages and filters ----------------------------------------------------------------


async def test_pages_follow_newest_first_and_stay_put_when_rows_arrive(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    # Ties on the time break by id, descending: 3 and 2 share a minute.
    for n, minutes in [(1, 1), (2, 2), (3, 2), (4, 3), (5, 4)]:
        await add_feedback(feedback_factory, turn, author, n, minutes)
    first = (await client.get("/admin/feedback?limit=2", headers=admin)).json()
    assert ids(first) == [uid(5), uid(4)]
    assert first["next_cursor"] is not None
    # A newer row arrives between the two requests: the next page does not move.
    await add_feedback(feedback_factory, turn, author, 6, 9)
    second = (
        await client.get(f"/admin/feedback?limit=2&cursor={first['next_cursor']}", headers=admin)
    ).json()
    assert ids(second) == [uid(3), uid(2)]
    third = (
        await client.get(f"/admin/feedback?limit=2&cursor={second['next_cursor']}", headers=admin)
    ).json()
    assert ids(third) == [uid(1)]
    assert third["next_cursor"] is None


async def test_the_limit_is_bounded_and_the_cursor_must_be_ours(
    client: httpx.AsyncClient, admin: dict[str, str]
) -> None:
    for query in ["limit=0", "limit=201", "cursor=not-a-cursor", "cursor=Zm9vfGJhcg"]:
        response = await client.get(f"/admin/feedback?{query}", headers=admin)
        assert response.status_code == 422, query
        assert response.json()["error"]["code"] == "validation_error"
    assert (await client.get("/admin/feedback?limit=200", headers=admin)).status_code == 200


async def seed_mixed(factory: Factory, turn: uuid.UUID, author: uuid.UUID) -> None:
    for n, rating, kind in [
        (1, "up", None),
        (2, "down", "wrong_source"),
        (3, "down", "missing"),
        (4, None, "unclear"),
        (5, None, "wrong_source"),
        (6, "up", "other"),
    ]:
        await add_feedback(factory, turn, author, n, n, rating=rating, kind=kind)


async def test_filters_select_by_rating_kind_and_time(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    await seed_mixed(feedback_factory, turn, author)

    async def read(query: str) -> list[int]:
        response = await client.get(f"/admin/feedback?{query}", headers=admin)
        assert response.status_code == 200, query
        return [i.int for i in ids(response.json())]

    assert await read("rating=up") == [6, 1]
    assert await read("rating=down") == [3, 2]
    assert await read("rating=none") == [5, 4]
    assert await read("kind=wrong_source") == [5, 2]
    assert await read("rating=down&kind=missing") == [3]
    since = (T0 + timedelta(minutes=3)).isoformat().replace("+00:00", "Z")
    until = (T0 + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    assert await read(f"since={since}") == [6, 5, 4, 3]
    # `until` is exclusive: the row made at that minute is out.
    assert await read(f"since={since}&until={until}") == [4, 3]
    assert await read("since=2026-12-01T09:04:00") == [6, 5, 4]  # a naive time is UTC
    for bad in ["rating=maybe", "kind=bogus", "since=yesterday"]:
        assert (await client.get(f"/admin/feedback?{bad}", headers=admin)).status_code == 422


async def test_the_summary_counts_what_the_filter_selects(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    empty = (await client.get("/admin/feedback/summary", headers=admin)).json()
    assert empty["total"] == 0
    assert [k["count"] for k in empty["kinds"]] == [0] * 5
    await seed_mixed(feedback_factory, turn, author)
    summary = (await client.get("/admin/feedback/summary", headers=admin)).json()
    assert {k: summary[k] for k in ("total", "up", "down", "unrated")} == {
        "total": 6,
        "up": 2,
        "down": 2,
        "unrated": 2,
    }
    assert {k["kind"]: k["count"] for k in summary["kinds"]} == {
        "wrong_source": 2,
        "wrong_conclusion": 0,
        "missing": 1,
        "unclear": 1,
        "other": 1,
    }
    down = (await client.get("/admin/feedback/summary?rating=down", headers=admin)).json()
    assert (down["total"], down["up"], down["down"], down["unrated"]) == (2, 0, 2, 0)
    assert sum(k["count"] for k in down["kinds"]) == 2


async def test_the_export_keeps_its_shape(
    client: httpx.AsyncClient,
    feedback_factory: Factory,
    answered: tuple[uuid.UUID, uuid.UUID],
    admin: dict[str, str],
) -> None:
    author, turn = answered
    await add_feedback(feedback_factory, turn, author, 1, 5, comment="x")
    exported = (await client.get("/chat/feedback", headers=admin)).json()
    assert [sorted(row) for row in exported] == [
        [
            "comment",
            "correction",
            "created_at",
            "id",
            "kind",
            "point_index",
            "rating",
            "turn_id",
            "user_id",
        ]
    ]
