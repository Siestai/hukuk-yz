"""The knowledge base as the agent sees it: `GET /kb/search` of `app` (docs/tasks/14-kb-search.md)
and the whole-text reads of a statute article, of a genelge section and of a unit of a
yönetmelik, tebliğ or genel yazı (task 27c).

The client is a protocol, so the graph is tested with a fake one. A hit is one record with the
matching passages (`matches`); a passage of an `internal_only` chunk comes without text and cannot
be read.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Literal, NamedTuple, Protocol, cast
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from agent.kunye import admin_act_section, statute_article
from hukuk_models import KB_GROUP_CATEGORIES, Band, LegalStatus, SourceKind
from hukuk_models.chat import CitationCategory, ReviewStatus, Verification
from hukuk_models.document_kunye import document_kunye, whole_unit
from hukuk_models.statute_groups import (
    STATUTE_GROUP,
    STATUTE_NAMED_QUOTA,
    STATUTE_RELATED_GROUP,
    named_group,
    named_group_law,
    statute_group,
)


class KbUnavailable(Exception):
    """/kb/search could not be reached or did not answer as the contract says."""


class KbMatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    chunk_id: str
    text: str | None = None
    char_start: int | None = None
    char_end: int | None = None


class KbHit(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source_id: str
    parent_id: str | None = None
    version_id: str | None = None
    category: CitationCategory
    title: str
    ref: str
    review_status: ReviewStatus
    # The confidence band of an `analyzed` record (a test source, decision K1).
    band: Band | None = None
    verification: Verification | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    # Task 27c: the kind of a document unit or genelge section, and the document's legal status.
    kind: SourceKind | None = None
    legal_status: LegalStatus | None = None
    score: float = 0.0
    matches: list[KbMatch] = []
    complete: bool = False
    # Task 27e: the list of a grouped search the hit came from ("statute", "statute_related",
    # "statute:6098", "decision", ...); None for any other hit (read whole, ungrouped search).
    group: str | None = None


# The field of law a decision search is limited to (`/kb/search?domain=`): decisions of unknown or
# mixed domain are kept by the knowledge base itself; other categories are not touched.
Domain = Literal["sosyal_guvenlik", "is_hukuku"]
# The categories of a grouped search, in the order the agent reads them (md. 28: types stay apart;
# K10 order, decisions last). One list for the knowledge base and the agent.
GROUP_CATEGORIES = cast(tuple[CitationCategory, ...], KB_GROUP_CATEGORIES)
# The quota keys of a grouped search: one per category, and (task 27e) the laws added after the
# core list and each named law that is not core (`hukuk_models.statute_groups`).
QUOTA_KEYS: tuple[str, ...] = (*GROUP_CATEGORIES, STATUTE_RELATED_GROUP, STATUTE_NAMED_QUOTA)

UnreadableReason = Literal["not_found", "gap", "not_in_force"]


class Unreadable(NamedTuple):
    """Why a genelge section or document unit was not read: `not_found`, or the status the
    knowledge base gave (`gap`: no text on file for the date; `not_in_force`)."""

    reason: UnreadableReason


class KbSearchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[KbHit] = Field(validation_alias="results")
    groups: dict[str, list[KbHit]] | None = None

    def in_read_order(self) -> list[KbHit]:
        """The hits of a grouped answer tagged with their list, in the order the agent reads them
        (`read_order`); an ungrouped answer as it came."""
        if self.groups is None:
            return self.items
        tagged = [
            h.model_copy(update={"group": key}) for key, hits in self.groups.items() for h in hits
        ]
        return read_order(tagged)


def _list_rank(group: str | None, category: str) -> int:
    """The core statutes, the named laws, the laws added later, then the other types in K10
    order: the statutes of one search stay together, the core ones first (task 27e)."""
    if category != "statute":
        return 3 + GROUP_CATEGORIES.index(cast(CitationCategory, category))
    if group is not None and named_group_law(group) is not None:
        return 1
    return 2 if group == STATUTE_RELATED_GROUP else 0


def read_order(hits: Sequence[KbHit]) -> list[KbHit]:
    """The hits of one grouped search in the agent's read order (`_list_rank`), each list in its
    ranking. The knowledge base's flat `results` keep the order the lists were introduced in
    (`hukuk_models.KB_RESULT_ORDER`); the agent reads by type, so it orders them itself."""
    return sorted(hits, key=lambda h: _list_rank(h.group, h.category))


def split_statutes(
    ranked: Sequence[KbHit],
    *,
    quotas: Mapping[str, int],
    laws: Sequence[str] = (),
    as_of: date | None = None,
) -> list[KbHit]:
    """One ranking of statute hits split into the lists of a grouped search, as the knowledge base
    splits them (`hukuk_models.statute_groups.statute_group`): each hit tagged with its list,
    each list cut to its quota, in read order. For a client that has no grouped search of its own
    (the eval's and the tests' fixture knowledge bases)."""
    named = set(laws)
    quota = {
        STATUTE_GROUP: quotas.get(STATUTE_GROUP, 0),
        STATUTE_RELATED_GROUP: quotas.get(STATUTE_RELATED_GROUP, 0),
        **{named_group(n): quotas.get(STATUTE_NAMED_QUOTA, 0) for n in named},
    }
    kept: list[KbHit] = []
    for hit in ranked:
        number = hit.ref.split(" ", 1)[0]
        group = statute_group(number, named=named, as_of=as_of)
        if group is not None and sum(h.group == group for h in kept) < quota.get(group, 0):
            kept.append(hit.model_copy(update={"group": group}))
    return read_order(kept)


class KbClient(Protocol):
    async def search(
        self,
        q: str,
        *,
        categories: Sequence[CitationCategory] = (),
        as_of: date | None = None,
        limit: int = 10,
    ) -> list[KbHit]: ...

    async def search_grouped(
        self,
        q: str,
        *,
        quotas: Mapping[str, int],
        as_of: date | None = None,
        domain: Domain | None = None,
        laws: Sequence[str] = (),
    ) -> list[KbHit]:
        """One search per list (`group_by_category=true`): at most `quotas[key]` records of each
        (`QUOTA_KEYS`), one per künye, tagged with their list, in `read_order`. A list missing
        from `quotas` or with quota 0 is not searched. `domain` limits the decisions; `laws` are
        the laws the question names (a named law that is not core is its own list, task 27e)."""
        ...

    async def read_article(self, ref: str, as_of: date) -> list[KbHit]: ...

    async def read_section(self, ref: str, as_of: date) -> KbHit | Unreadable: ...

    async def read_unit(self, ref: str, as_of: date) -> list[KbHit] | Unreadable:
        """A unit of a yönetmelik, tebliğ or genel yazı by its künye ("<key> m.4"), whole: the
        unit, or its parts in order ("m.4/1", "m.4/2") when the document holds it split."""
        ...


class HttpKbClient:
    def __init__(
        self,
        base_url: str,
        service_key: SecretStr,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-Service-Key": service_key.get_secret_value()},
            timeout=timeout,
            transport=transport,
        )

    async def search(
        self,
        q: str,
        *,
        categories: Sequence[CitationCategory] = (),
        as_of: date | None = None,
        limit: int = 10,
    ) -> list[KbHit]:
        params: dict[str, str | int | list[str]] = {"q": q, "limit": limit}
        if categories:
            params["category"] = list(categories)
        if as_of is not None:
            params["as_of"] = as_of.isoformat()
        return await self._search(params)

    async def search_grouped(
        self,
        q: str,
        *,
        quotas: Mapping[str, int],
        as_of: date | None = None,
        domain: Domain | None = None,
        laws: Sequence[str] = (),
    ) -> list[KbHit]:
        # The plan's laws are the question's (`laws`): the app does not read laws from `q`, a
        # query the intake model may have written (review of 27e).
        params: dict[str, str | int | list[str]] = {
            "q": q,
            "group_by_category": "true",
            "laws_from_query": "false",
        }
        for key in QUOTA_KEYS:
            params[f"limit_{key}"] = quotas.get(key, 0)
        if as_of is not None:
            params["as_of"] = as_of.isoformat()
        if domain is not None:
            params["domain"] = domain
        if laws:
            params["laws"] = list(laws)
        return await self._search(params)

    async def _search(self, params: dict[str, str | int | list[str]]) -> list[KbHit]:
        try:
            response = await self._http.get("/kb/search", params=params)
            response.raise_for_status()
            hits = KbSearchResponse.model_validate(response.json()).in_read_order()
            # One source parent can contain many articles/versions. Keep the read unit identity
            # so search and full article reads merge without collapsing unrelated articles.
            return [
                h.model_copy(update={"source_id": h.version_id or h.parent_id or h.source_id})
                for h in hits
            ]
        except (httpx.HTTPError, ValueError) as exc:
            raise KbUnavailable(str(exc)) from exc

    async def read_article(self, ref: str, as_of: date) -> list[KbHit]:
        found = statute_article(ref)
        if found is None:
            return []
        number, article = found
        # The route takes the number as a path: a '/' ("18/A") stays a separator, not %2F.
        try:
            response = await self._http.get(
                f"/statutes/{number}/articles/{quote(article, safe='/')}",
                params={"as_of": as_of.isoformat()},
            )
            if response.status_code == 404:
                return []
            response.raise_for_status()
            data = response.json()
            if data["status"] != "found":
                return []
            version = data.get("version")
            if not version or not version.get("text"):
                return []
            review_status = data["review_status"]
            # An unreviewed article has no published row: its extraction is the record, the
            # same one a search hit of it names.
            source_id = str(version["id"] if review_status == "approved" else data["extraction_id"])
            return [
                KbHit(
                    source_id=source_id,
                    category="statute",
                    title=f"{number} m.{article}",
                    ref=ref,
                    review_status=review_status,
                    band=data.get("band"),
                    valid_from=version.get("valid_from"),
                    valid_to=version.get("valid_to"),
                    complete=True,
                    matches=[
                        KbMatch(
                            chunk_id=source_id,
                            text=version["text"],
                            char_start=0,
                            char_end=len(version["text"]),
                        )
                    ],
                )
            ]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise KbUnavailable("article read failed") from exc

    async def read_section(self, ref: str, as_of: date) -> KbHit | Unreadable:
        found = admin_act_section(ref)
        if found is None or found.section is None:
            return Unreadable("not_found")
        try:
            # The route names the genelge with a dash for the slash: "2020-8".
            response = await self._http.get(
                f"/admin-acts/{found.act.replace('/', '-')}/sections/{quote(found.section)}",
                params={"as_of": as_of.isoformat()},
            )
            if response.status_code == 404:
                return Unreadable("not_found")
            response.raise_for_status()
            data = response.json()
            if data["status"] in ("gap", "not_in_force"):
                return Unreadable(data["status"])
            version = data.get("version")
            if data["status"] != "found" or not version or not version.get("text"):
                return Unreadable("not_found")
            source_id = str(data["extraction_id"])
            return KbHit(
                source_id=source_id,
                category="admin_act",
                title=data["citation"],
                ref=data["citation"],
                review_status=data["review_status"],
                band=data.get("band"),
                valid_from=version.get("valid_from"),
                valid_to=version.get("valid_to"),
                legal_status=data.get("legal_status"),
                complete=True,
                matches=[
                    KbMatch(
                        chunk_id=source_id,
                        text=version["text"],
                        char_start=0,
                        char_end=len(version["text"]),
                    )
                ],
            )
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise KbUnavailable("section read failed") from exc

    async def read_unit(self, ref: str, as_of: date) -> list[KbHit] | Unreadable:
        found = document_kunye(ref)
        if found is None or found.unit is None:
            return Unreadable("not_found")
        try:
            first = await self._unit(found.key, found.unit, as_of)
            if first is None:
                return Unreadable("not_found")
            if first["status"] == "found":
                return [_unit_hit(first)]
            if first["status"] == "not_in_force":
                return Unreadable("not_in_force")
            # Not a unit of its own: the parts of a long one, if the document holds it split.
            listing = await self._http.get(f"/documents/{quote(found.key, safe='')}/units")
            if listing.status_code == 404:
                return Unreadable("not_found")
            listing.raise_for_status()
            parts = [
                u["unit"]
                for u in listing.json()["units"]
                if u["unit"] != found.unit and whole_unit(u["unit"]) == found.unit
            ]
            hits = []
            for part in parts:
                data = await self._unit(found.key, part, as_of)
                if data is not None and data["status"] == "not_in_force":
                    return Unreadable("not_in_force")
                if data is not None and data["status"] == "found":
                    hits.append(_unit_hit(data))
            return hits or Unreadable("not_found")
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise KbUnavailable("unit read failed") from exc

    async def _unit(self, key: str, unit: str, as_of: date) -> dict[str, Any] | None:
        """`GET /documents/{key}/units/{unit}`; None when the document has no readable unit."""
        response = await self._http.get(
            f"/documents/{quote(key, safe='')}/units/{quote(unit, safe='/')}",
            params={"as_of": as_of.isoformat()},
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return cast(dict[str, Any], response.json())

    async def aclose(self) -> None:
        await self._http.aclose()


def _unit_hit(data: dict[str, Any]) -> KbHit:
    """A document unit the knowledge base returned `found` as a hit read whole: the record is its
    extraction, as in a search hit of it."""
    source_id = str(data["extraction_id"])
    return KbHit(
        source_id=source_id,
        category=data["category"],
        title=data["label"],
        ref=data["citation"],
        review_status=data["review_status"],
        band=data.get("band"),
        valid_from=data.get("doc_date"),
        kind=data.get("kind"),
        legal_status=data.get("legal_status"),
        complete=True,
        matches=[
            KbMatch(chunk_id=source_id, text=data["text"], char_start=0, char_end=len(data["text"]))
        ],
    )
