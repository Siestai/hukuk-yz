"""The document legal status of a source (task 27b), as the loaders write it.

A record of `hukuk-ingest documents` (and of `hukuk-ingest statutes` for a law registered with
`status_from_file`) states the status of its document (`hukuk_ingest.documents.status`). The
loader writes it on the new source; a rerun brings an existing source in line with the record,
so a status read later (a file renamed "MÜLGA ...") reaches the database without a new
extraction. It is a fact about the document, not a version of it: the column is updated in
place, as `source.status` is.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.common import LegalStatus, Source


async def align(
    factory: async_sessionmaker[AsyncSession], wanted: Iterable[tuple[uuid.UUID, LegalStatus]]
) -> int:
    """Set `legal_status` of each source to the wanted one where it differs; returns how many
    changed."""
    changed = 0
    async with factory() as session:
        for source_id, status in wanted:
            result = await session.execute(
                update(Source)
                .where(Source.id == source_id, Source.legal_status != status)
                .values(legal_status=status)
            )
            changed += int(getattr(result, "rowcount", 0))
        await session.commit()
    return changed
