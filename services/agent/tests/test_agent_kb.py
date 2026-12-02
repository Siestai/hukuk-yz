"""The HTTP client of `/kb/search`: what it sends and how it reads the answer."""

from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agent.kb import HttpKbClient, KbHit, KbUnavailable, Unreadable, UnreadableReason

BODY = {
    "results": [
        {
            "source_id": "statute:4857:m18",
            "category": "statute",
            "title": "4857 sayılı İş Kanunu m.18",
            "ref": "4857 m.18",
            "review_status": "approved",
            "verification": None,
            "valid_from": "2017-01-01",
            "valid_to": None,
            "score": 0.9,
            "matches": [
                {"chunk_id": "c1", "text": "metin", "char_start": 0, "char_end": 5, "extra": 1},
                {"chunk_id": "c2", "text": None},
            ],
        }
    ],
}


def client(handler: httpx.MockTransport) -> HttpKbClient:
    return HttpKbClient("http://app.test", SecretStr("secret-key"), 5.0, transport=handler)


async def test_the_search_sends_the_service_key_and_the_filters() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    hits = await client(httpx.MockTransport(handle)).search(
        "4857 m.18", categories=["statute"], as_of=date(2026, 10, 3), limit=5
    )

    request = seen[0]
    assert request.headers["X-Service-Key"] == "secret-key"
    assert request.url.path == "/kb/search"
    assert request.url.params["q"] == "4857 m.18"
    assert request.url.params["category"] == "statute"
    assert request.url.params["as_of"] == "2026-10-03"
    assert request.url.params["limit"] == "5"
    assert hits[0].valid_from == date(2017, 1, 1)
    assert [m.text for m in hits[0].matches] == ["metin", None]


async def test_no_filter_is_sent_when_none_is_given() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"results": []})

    assert await client(httpx.MockTransport(handle)).search("q") == []
    assert set(seen[0].url.params) == {"q", "limit"}


async def test_a_grouped_search_sends_the_quotas_and_the_domain() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=BODY)

    hits = await client(httpx.MockTransport(handle)).search_grouped(
        "4857 m.18",
        quotas={"statute": 3, "decision": 1},
        as_of=date(2026, 10, 3),
        domain="sosyal_guvenlik",
    )

    params = seen[0].url.params
    assert params["group_by_category"] == "true"
    # A category with no quota is sent as 0: the server's own default is not used.
    assert (params["limit_statute"], params["limit_admin_act"], params["limit_decision"]) == (
        "3",
        "0",
        "1",
    )
    assert (params["as_of"], params["domain"]) == ("2026-10-03", "sosyal_guvenlik")
    assert "limit" not in params
    assert [h.source_id for h in hits] == ["statute:4857:m18"]


async def test_a_grouped_search_without_a_domain_sends_none() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"results": []})

    await client(httpx.MockTransport(handle)).search_grouped("q", quotas={"statute": 2})
    assert set(seen[0].url.params) == {
        "q",
        "group_by_category",
        "limit_statute",
        "limit_regulation",
        "limit_admin_act",
        "limit_general_letter",
        "limit_decision",
    }
    # A type not in the quotas is asked for none (task 27c: every type its own quota).
    assert seen[0].url.params["limit_regulation"] == "0"
    assert seen[0].url.params["limit_statute"] == "2"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"hits": []}),
    ],
)
async def test_a_failure_or_an_unexpected_answer_is_kb_unavailable(
    response: httpx.Response,
) -> None:
    kb = client(httpx.MockTransport(lambda request: response))

    with pytest.raises(KbUnavailable):
        await kb.search("q")


async def test_full_article_read_has_neighboring_paragraphs_and_stable_version_id() -> None:
    text = "(1) Birinci fıkra.\n(2) İkinci fıkra."
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "status": "found",
                "review_status": "approved",
                "version": {
                    "id": "version-18",
                    "text": text,
                    "valid_from": "2003-06-10",
                    "valid_to": None,
                },
            },
        )

    hits = await client(httpx.MockTransport(handle)).read_article("4857 m.18", date(2026, 10, 3))
    assert seen[0].url.path == "/statutes/4857/articles/18"
    assert seen[0].headers["x-service-key"] == "secret-key"
    assert hits[0].complete
    assert hits[0].source_id == "version-18"
    assert hits[0].matches[0].text == text
    assert hits[0].matches[0].char_start == 0
    assert hits[0].matches[0].char_end == len(text)
    assert (hits[0].review_status, hits[0].band) == ("approved", None)


async def test_an_unreviewed_article_read_keeps_its_status_and_band() -> None:
    body = {
        "status": "found",
        "review_status": "analyzed",
        "band": "medium",
        "extraction_id": "extraction-18",
        "version": {"text": "(1) Birinci fıkra.", "valid_from": "2003-06-10", "valid_to": None},
    }
    kb = client(httpx.MockTransport(lambda request: httpx.Response(200, json=body)))

    hits = await kb.read_article("4857 m.18", date(2026, 10, 3))

    assert (hits[0].review_status, hits[0].band) == ("analyzed", "medium")
    assert hits[0].complete
    # No published row to name: the extraction is the record, as it is for a search hit.
    assert hits[0].source_id == "extraction-18"


async def test_an_article_read_that_does_not_say_its_review_status_is_not_trusted() -> None:
    body = {"status": "found", "version": {"id": "version-18", "text": "(1) Birinci fıkra."}}
    kb = client(httpx.MockTransport(lambda request: httpx.Response(200, json=body)))

    with pytest.raises(KbUnavailable):
        await kb.read_article("4857 m.18", date(2026, 10, 3))


async def test_an_unreviewed_search_hit_keeps_its_band() -> None:
    unreviewed = {**BODY["results"][0], "review_status": "analyzed", "band": "high"}
    body = {"results": [unreviewed, BODY["results"][0]]}
    kb = client(httpx.MockTransport(lambda request: httpx.Response(200, json=body)))

    hits = await kb.search("4857")

    assert [(h.review_status, h.band) for h in hits] == [("analyzed", "high"), ("approved", None)]


@pytest.mark.parametrize(
    "body",
    [
        {"status": "gap"},
        {"status": "unknown_article"},
        {"status": "found", "review_status": "approved", "version": {"text": ""}},
    ],
)
async def test_missing_article_never_falls_back_to_search_excerpts(body: dict[str, Any]) -> None:
    from agent.nodes import _read_ref
    from agent.topics import SourceRef

    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json=body)

    kb = client(httpx.MockTransport(handle))
    assert await _read_ref(
        kb, SourceRef(category="statute", ref="4857 m.18"), date(2026, 10, 3)
    ) == ([], [{"ref": "4857 m.18", "reason": "not_found"}])
    assert seen == ["/statutes/4857/articles/18"]


async def test_search_uses_read_unit_identity_instead_of_collapsing_articles() -> None:
    a = {
        **BODY["results"][0],
        "source_id": "same-statute",
        "parent_id": "article-18",
        "version_id": "version-18",
    }
    b = {**a, "parent_id": "article-19", "version_id": "version-19", "ref": "4857 m.19"}
    kb = client(httpx.MockTransport(lambda request: httpx.Response(200, json={"results": [a, b]})))
    hits = await kb.search("4857")
    assert [h.source_id for h in hits] == ["version-18", "version-19"]


SECTION = {
    "status": "found",
    "ref": "2020/8",
    "section_no": "2.6.2.5",
    "citation": "2020/8 m.2.6.2.5",
    "title": "İdari Para Cezaları Genelgesi",
    "version": {
        "text": "Peşin ödeme indirimi",
        "heading": "Peşin ödeme",
        "valid_from": "2020-03-20",
        "valid_to": None,
    },
    "review_status": "analyzed",
    "band": "high",
    "extraction_id": "extraction-1",
    "source_id": "file-1",
}


async def test_a_genelge_section_is_read_whole_with_its_status_and_band() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=SECTION)

    read = await client(httpx.MockTransport(handle)).read_section(
        "2020/8 m.2.6.2.5", date(2026, 10, 3)
    )

    assert seen[0].url.path == "/admin-acts/2020-8/sections/2.6.2.5"
    assert seen[0].url.params["as_of"] == "2026-10-03"
    assert seen[0].headers["x-service-key"] == "secret-key"
    assert isinstance(read, KbHit)
    assert (read.source_id, read.category, read.ref) == (
        "extraction-1",
        "admin_act",
        "2020/8 m.2.6.2.5",
    )
    assert (read.review_status, read.band, read.complete) == ("analyzed", "high", True)
    assert read.valid_from == date(2020, 3, 20)
    assert [(m.text, m.char_start) for m in read.matches] == [("Peşin ödeme indirimi", 0)]


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(404, json={"code": "not_found"}), "not_found"),
        (
            httpx.Response(200, json={"status": "unknown_section", "reason": "not_published"}),
            "not_found",
        ),
        (httpx.Response(200, json={**SECTION, "status": "gap", "version": None}), "gap"),
        (
            httpx.Response(200, json={**SECTION, "status": "not_in_force", "reason": "repealed"}),
            "not_in_force",
        ),
    ],
)
async def test_only_a_found_section_is_read_and_the_rest_say_why(
    response: httpx.Response, reason: UnreadableReason
) -> None:
    kb = client(httpx.MockTransport(lambda request: response))

    assert await kb.read_section("2020/8 m.2.6.2.5", date(2026, 10, 3)) == Unreadable(reason)


async def test_a_section_read_that_fails_is_kb_unavailable() -> None:
    kb = client(httpx.MockTransport(lambda request: httpx.Response(503)))

    with pytest.raises(KbUnavailable):
        await kb.read_section("2020/8 m.2.6.2.5", date(2026, 10, 3))


# Task 27c: a unit of a yönetmelik, tebliğ or genel yazı, read through the document endpoint.

DOC_KEY = "yonetmelik-yillik-ucretli-izin-yonetmeligi"


def unit_body(unit: str, text: str = "Yıllık izin hakkı", **extra: Any) -> dict[str, Any]:
    return {
        "status": "found",
        "key": DOC_KEY,
        "unit": unit,
        "citation": f"{DOC_KEY} {unit}",
        "label": f"Yıllık Ücretli İzin Yönetmeliği {unit}",
        "title": "Yıllık Ücretli İzin Yönetmeliği",
        "kind": "yonetmelik",
        "category": "regulation",
        "legal_status": "mulga",
        "doc_date": "2003-08-03",
        "heading": "Hak",
        "text": text,
        "review_status": "analyzed",
        "band": "high",
        "file_sha256": "ab" * 32,
        "source_id": "src-1",
        "extraction_id": f"ext-{unit}",
        **extra,
    }


async def test_a_document_unit_is_read_whole_with_its_kind_and_legal_status() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=unit_body("m.4"))

    read = await client(httpx.MockTransport(handle)).read_unit(f"{DOC_KEY} m.4", date(2026, 10, 3))

    assert seen[0].url.path == f"/documents/{DOC_KEY}/units/m.4"
    assert seen[0].url.params["as_of"] == "2026-10-03"
    assert isinstance(read, list) and len(read) == 1
    hit = read[0]
    assert (hit.source_id, hit.category, hit.ref, hit.title) == (
        "ext-m.4",
        "regulation",
        f"{DOC_KEY} m.4",
        "Yıllık Ücretli İzin Yönetmeliği m.4",
    )
    assert (hit.kind, hit.legal_status, hit.review_status, hit.band) == (
        "yonetmelik",
        "mulga",
        "analyzed",
        "high",
    )
    assert hit.complete and hit.valid_from == date(2003, 8, 3)


async def test_a_unit_the_document_holds_split_is_read_part_by_part() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        path = request.url.path
        if path.endswith("/units"):
            units = ["m.3", "m.4/1", "m.4/2", "m.40"]
            return httpx.Response(200, json={"units": [{"unit": u} for u in units]})
        unit = path.split("/units/")[1]
        if unit == "m.4":
            return httpx.Response(200, json={"status": "unknown_unit", "reason": "not_published"})
        return httpx.Response(200, json=unit_body(unit, f"parça {unit}"))

    read = await client(httpx.MockTransport(handle)).read_unit(f"{DOC_KEY} m.4", date(2026, 1, 1))

    assert isinstance(read, list)
    assert [h.ref for h in read] == [f"{DOC_KEY} m.4/1", f"{DOC_KEY} m.4/2"]
    # A part keeps its slash in the path (the route takes the unit as a path).
    assert f"/documents/{DOC_KEY}/units/m.4/2" in seen


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(404, json={"code": "not_found"}), "not_found"),
        (httpx.Response(200, json={**unit_body("m.4"), "status": "not_in_force"}), "not_in_force"),
    ],
)
async def test_a_document_unit_that_cannot_be_read_says_why(
    response: httpx.Response, reason: UnreadableReason
) -> None:
    kb = client(httpx.MockTransport(lambda request: response))

    assert await kb.read_unit(f"{DOC_KEY} m.4", date(2001, 1, 1)) == Unreadable(reason)
    assert await kb.read_unit("4857 m.18", date(2001, 1, 1)) == Unreadable("not_found")


async def test_a_unit_neither_whole_nor_split_is_not_found_and_a_failure_is_unavailable() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/units"):
            return httpx.Response(200, json={"units": [{"unit": "m.3"}]})
        return httpx.Response(200, json={"status": "unknown_unit", "reason": "not_published"})

    assert await client(httpx.MockTransport(handle)).read_unit(
        f"{DOC_KEY} m.4", date(2026, 1, 1)
    ) == Unreadable("not_found")
    with pytest.raises(KbUnavailable):
        await client(httpx.MockTransport(lambda r: httpx.Response(503))).read_unit(
            f"{DOC_KEY} m.4", date(2026, 1, 1)
        )


async def test_a_search_hit_carries_the_kind_and_the_legal_status() -> None:
    body = {
        "results": [
            {
                **BODY["results"][0],
                "category": "general_letter",
                "ref": "genel-yazi-2024-11-19-106354419 b.1",
                "kind": "genel_yazi",
                "legal_status": "bilinmiyor",
            }
        ]
    }
    kb = client(httpx.MockTransport(lambda request: httpx.Response(200, json=body)))

    hits = await kb.search_grouped("q", quotas={"general_letter": 2})

    assert (hits[0].category, hits[0].kind, hits[0].legal_status) == (
        "general_letter",
        "genel_yazi",
        "bilinmiyor",
    )
