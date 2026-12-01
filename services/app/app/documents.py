"""Yönetmelik, tebliğ and genel yazı API (task 27b): a unit of a document and the list of them.

    GET /documents/{key}/units/{unit}?as_of=YYYY-MM-DD
    GET /documents/{key}/units

`key` is the document key ("yonetmelik-yillik-ucretli-izin-yonetmeligi",
"genel-yazi-2024-11-19-106354419"), `unit` the unit as cited ("m.4", "4", "Geçici 1", "b.2",
"1.1", "m.4/2"). The units come from `app.loaders.documents`; they have no approval path, so
which of them may be read is decided by the bands of `KB_TEST_SOURCE_BANDS` alone, as for genelge
sections (`app.admin_acts.newest_load_ids`): the newest load, the newest extraction of each unit,
never `low`, never a rejected one. The response carries the document's legal status
(`source.legal_status`) and date; a unit is dated by its document, and a document without a
date is in force on any day. Genelges, iç emirleri and talimatlar are read at `/admin-acts`.
"""

from collections.abc import Collection
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends
from sqlalchemy import Select, case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin_acts import UnreviewedBands, newest_load_ids
from app.auth import Db, kb_reader
from app.errors import ApiError
from app.models.common import DOCUMENT_PARSER_NAME, Extraction, Source
from app.statutes import parse_date
from hukuk_ingest.documents import citation
from hukuk_models import Band, DocumentUnitAsOf, DocumentUnits, ErrorCode

router = APIRouter(prefix="/documents", tags=["documents"], dependencies=[Depends(kb_reader)])

FOUND, NOT_IN_FORCE, UNKNOWN_UNIT = "found", "not_in_force", "unknown_unit"
REVIEW_STATUS: Literal["analyzed"] = "analyzed"


def readable_unit_ids(bands: Collection[str], key: str | None = None) -> Select[Any]:
    """Ids of the extractions a document unit is read from (of one document if `key` is
    given)."""
    return newest_load_ids(DOCUMENT_PARSER_NAME, "doc_key", "unit", bands, key)


def normalize_unit(raw: str) -> list[str]:
    """The stored units a cited unit may be, the unit as typed (trimmed) first: "4" is a unit
    "4" (a numbered heading) if the document has one, else "m.4"; "geçici 1" is "Geçici 1"."""
    raw = " ".join(raw.split())
    if raw[:1].isdigit():
        return [raw, f"m.{raw}"]
    head, _, rest = raw.partition(" ")
    lower = head.replace("İ", "i").replace("I", "ı").lower()
    titled = lower[:1].upper() + lower[1:] if lower in ("geçici", "ek") else head
    return list(dict.fromkeys([raw, f"{titled} {rest}".strip()]))


def _label(e: Extraction) -> str:
    doc = e.fields["document"]
    return citation.unit_label(doc["label"], doc["kind"], e.fields["unit"])


async def unit_as_of(
    db: AsyncSession, key: str, unit: str, as_of: date, bands: frozenset[Band]
) -> dict[str, Any]:
    """`DocumentUnitAsOf` of a unit for `as_of`: the exact unit first, then its aliases
    (`normalize_unit`)."""
    candidates = normalize_unit(unit)
    stored = Extraction.fields["unit"].as_string()
    row = (
        await db.execute(
            select(Extraction, Source)
            .join(Source, Source.id == Extraction.source_id)
            .where(Extraction.id.in_(readable_unit_ids(bands, key)), stored.in_(candidates))
            .order_by(case({c: k for k, c in enumerate(candidates)}, value=stored), Extraction.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return {"status": UNKNOWN_UNIT, "reason": "not_published"}
    extraction, source = row
    f = extraction.fields
    doc = f["document"]
    issued = date.fromisoformat(doc["date"]) if doc["date"] else None
    base = {
        "key": key,
        "unit": f["unit"],
        "citation": citation.citation(key, f["unit"]),
        "label": _label(extraction),
        "title": source.title,
        "kind": doc["kind"],
        "category": source.category.value,
        "legal_status": source.legal_status.value,
        "doc_date": issued,
        "heading": f["heading"],
        "review_status": REVIEW_STATUS,
        "band": extraction.confidence["band"],
        "warnings": extraction.warnings,
        "file_sha256": f["file_sha256"],
        "source_id": extraction.source_id,
        "extraction_id": extraction.id,
    }
    if issued is not None and as_of < issued:
        return {"status": NOT_IN_FORCE, **base}
    return {"status": FOUND, "text": f["text"], **base}


async def readable_units(
    db: AsyncSession, key: str, bands: frozenset[Band]
) -> dict[str, Any] | None:
    """`DocumentUnits` of a document; None when no unit is readable."""
    rows = (
        await db.execute(
            select(Extraction, Source)
            .join(Source, Source.id == Extraction.source_id)
            .where(Extraction.id.in_(readable_unit_ids(bands, key)))
            .order_by(Extraction.fields["ordinal"].as_integer(), Extraction.id)
        )
    ).all()
    if not rows:
        return None
    first, source = rows[0]
    doc = first.fields["document"]
    return {
        "key": key,
        "title": source.title,
        "kind": doc["kind"],
        "category": source.category.value,
        "legal_status": source.legal_status.value,
        "doc_date": date.fromisoformat(doc["date"]) if doc["date"] else None,
        "units": [
            {
                "unit": e.fields["unit"],
                "heading": e.fields["heading"],
                "citation": citation.citation(key, e.fields["unit"]),
                "label": _label(e),
                "review_status": REVIEW_STATUS,
                "band": e.confidence["band"],
                "extraction_id": e.id,
            }
            for e, _ in rows
        ],
    }


@router.get("/{key}/units")
async def list_units(key: str, db: Db, bands: UnreviewedBands) -> DocumentUnits:
    result = await readable_units(db, key.strip(), bands)
    if result is None:
        raise ApiError(404, ErrorCode.not_found, {"key": key})
    return DocumentUnits.model_validate(result)


# `path`: a part of a long unit is cited with a slash ("m.4/2", task 27c).
@router.get("/{key}/units/{unit:path}", response_model_exclude_unset=True)
async def get_unit(
    key: str, unit: str, as_of: str, db: Db, bands: UnreviewedBands
) -> DocumentUnitAsOf:
    day = parse_date(as_of)
    key = key.strip()
    result = await unit_as_of(db, key, unit, day, bands)
    if result["status"] == UNKNOWN_UNIT and not await db.scalar(
        select(readable_unit_ids(bands, key).exists())
    ):
        raise ApiError(404, ErrorCode.not_found, {"key": key})
    return DocumentUnitAsOf.model_validate(result)
