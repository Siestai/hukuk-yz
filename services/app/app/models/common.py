"""Declarative base, shared enums, mixins and the common tables (data-model.md §3).

Enum values are the Postgres enum labels (snake_case, ASCII). The migration repeats the
labels literally; tests/test_orm_consistency.py checks that the two stay in sync.
"""

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        str: Text,
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(Text),
        dict[str, Any]: JSONB,
    }


class PgEnum(enum.Enum):
    """Enum whose members are named after, and valued as, their Postgres labels."""

    @classmethod
    def pg_type(cls, name: str) -> ENUM:
        return ENUM(
            cls,
            name=name,
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        )


class SourceCategory(PgEnum):
    """A..H of data-model.md §2."""

    statute = "statute"  # A
    treaty = "treaty"  # B
    decision = "decision"  # C
    admin_act = "admin_act"  # D
    collective_agreement = "collective_agreement"  # E
    case_document = "case_document"  # F (not a KB table; label reserved)
    doctrine = "doctrine"  # G
    calc = "calc"  # H
    # Task 27b: yönetmelik and tebliğ; genel yazı. Genelge, iç emri and talimat stay `admin_act`.
    regulation = "regulation"
    general_letter = "general_letter"


class SourceRank(PgEnum):
    official_primary = "official_primary"
    official_secondary = "official_secondary"
    editorial = "editorial"
    academic = "academic"


class License(PgEnum):
    public = "public"
    licensed = "licensed"
    internal_only = "internal_only"
    unknown = "unknown"


class RecordStatus(PgEnum):
    draft = "draft"
    analyzed = "analyzed"
    approved = "approved"
    published = "published"
    superseded = "superseded"
    withdrawn = "withdrawn"
    failed = "failed"
    rejected = "rejected"


class IngestKind(PgEnum):
    upload = "upload"
    crawl = "crawl"
    bulk = "bulk"


class IngestStatus(PgEnum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"


class ReviewDecision(PgEnum):
    approve = "approve"
    edit = "edit"
    reject = "reject"
    reopen = "reopen"


class Court(PgEnum):
    aym = "aym"
    yargitay = "yargitay"
    danistay = "danistay"
    bam = "bam"
    bim = "bim"
    ilk_derece = "ilk_derece"
    aihm = "aihm"
    abad = "abad"
    foreign = "foreign"


class CourtLevel(PgEnum):
    aym = "aym"
    ibk = "ibk"
    hgk_iddk = "hgk_iddk"
    daire = "daire"
    bam_bim = "bam_bim"
    ilk_derece = "ilk_derece"
    international = "international"


class Jurisdiction(PgEnum):
    adli = "adli"
    idari = "idari"


class TextCompleteness(PgEnum):
    full = "full"
    excerpt = "excerpt"
    summary_only = "summary_only"


class Verification(PgEnum):
    unverified = "unverified"
    verified_official = "verified_official"
    verified_uyap = "verified_uyap"
    mismatch = "mismatch"
    not_in_source = "not_in_source"


class ConfidenceBand(PgEnum):
    """The confidence band the loader gave an extraction (`extraction.confidence['band']`), as a
    chunk of it carries it (task 27a)."""

    high = "high"
    medium = "medium"
    low = "low"


class DecisionDomain(PgEnum):
    """Field of law of a decision (task 25b; rule in `app.decision_domain`)."""

    sosyal_guvenlik = "sosyal_guvenlik"
    is_hukuku = "is_hukuku"
    karma = "karma"
    bilinmiyor = "bilinmiyor"


class LegalStatus(PgEnum):
    """Whether a whole document is in force (task 27b): set only from an explicit statement in its
    file name or head (`hukuk_ingest.documents.status`), never inferred."""

    yururlukte = "yururlukte"
    mulga = "mulga"
    bilinmiyor = "bilinmiyor"


class ChangeKind(PgEnum):
    original = "original"
    amended = "amended"
    repealed = "repealed"
    added = "added"


class StatuteKind(PgEnum):
    kanun = "kanun"
    khk = "khk"
    yonetmelik = "yonetmelik"
    tuzuk = "tuzuk"
    teblig = "teblig"


class AdminIssuer(PgEnum):
    sgk = "sgk"
    csgb = "csgb"
    hazine = "hazine"
    other = "other"


class AdminKind(PgEnum):
    genelge = "genelge"
    teblig = "teblig"
    genel_yazi = "genel_yazi"
    gorus = "gorus"
    talimat = "talimat"


class ChunkKind(PgEnum):
    body = "body"
    editorial_summary = "editorial_summary"


class DocumentType(PgEnum):
    kanun = "kanun"
    cbk = "cbk"
    yonetmelik = "yonetmelik"
    teblig = "teblig"
    genelge = "genelge"
    genel_yazi = "genel_yazi"
    ic_emri = "ic_emri"
    karar = "karar"
    kitap = "kitap"
    hesap_tablosu = "hesap_tablosu"
    gorus = "gorus"
    diger = "diger"


class ScanStatus(PgEnum):
    queued = "queued"
    running = "running"
    done = "done"
    needs_ocr = "needs_ocr"
    unsupported = "unsupported"
    failed = "failed"


class ReviewStatus(PgEnum):
    """A human has not yet / has confirmed the type and fields of an uploaded file (task 13)."""

    pending = "pending"
    approved = "approved"


# Enum class -> Postgres type name; the migration creates exactly these.
ENUM_TYPES: dict[str, type[PgEnum]] = {
    "source_category": SourceCategory,
    "source_rank": SourceRank,
    "license": License,
    "record_status": RecordStatus,
    "ingest_kind": IngestKind,
    "ingest_status": IngestStatus,
    "review_decision": ReviewDecision,
    "court": Court,
    "court_level": CourtLevel,
    "jurisdiction": Jurisdiction,
    "text_completeness": TextCompleteness,
    "verification": Verification,
    "change_kind": ChangeKind,
    "statute_kind": StatuteKind,
    "admin_issuer": AdminIssuer,
    "admin_kind": AdminKind,
    "chunk_kind": ChunkKind,
    "document_type": DocumentType,
    "scan_status": ScanStatus,
    "review_status": ReviewStatus,
    "decision_domain": DecisionDomain,
    "confidence_band": ConfidenceBand,
    "legal_status": LegalStatus,
}


class UuidPkMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )


class ProvenanceMixin:
    """Embedded provenance of every typed KB record (data-model.md §3, §1 rule 2-3)."""

    # Indexed: every "which typed row belongs to this source / extraction / review" lookup
    # on the review screen would otherwise be a seq scan.
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source.id"), index=True)
    extraction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("extraction.id"), index=True)
    review_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("review.id"), index=True)
    recorded_at: Mapped[datetime] = mapped_column(server_default=func.now())
    superseded_at: Mapped[datetime | None]
    # No user table yet; free text so system actors ("bulk-import") fit too.
    recorded_by: Mapped[str | None]


class BitemporalMixin:
    """Legal validity axis; null valid_to = still in force (data-model.md §1 rule 2)."""

    valid_from: Mapped[date]
    valid_to: Mapped[date | None]


# Strict: daterange(valid_from, valid_to) is [from, to), so from = to would be an empty range
# that never overlaps anything (bypassing the EXCLUDE) and is never returned by an as_of query.
# The migration repeats this literal; tests/test_orm_consistency.py checks they match.
VALID_RANGE = "valid_to IS NULL OR valid_from < valid_to"


def valid_range_check() -> CheckConstraint:
    """CHECK for every *_version table; the naming convention yields ck_<table>_valid_range."""
    return CheckConstraint(VALID_RANGE, name="valid_range")


def no_overlap(table: str, key_column: str) -> ExcludeConstraint:
    """Forbid overlapping live versions of one key (named ex_<table>_no_overlap).

    Superseded rows (superseded_at set) are history and may overlap. Needs btree_gist.
    """
    return ExcludeConstraint(
        (key_column, "="),
        (text("daterange(valid_from, valid_to)"), "&&"),
        using="gist",
        where=text("superseded_at IS NULL"),
        name=f"ex_{table}_no_overlap",
    )


class Source(UuidPkMixin, Base):
    """data-model.md §3: parent identity of every source record."""

    __tablename__ = "source"
    # The review queue always filters by category, then status.
    __table_args__ = (Index("ix_source_category_status", "category", "status"),)

    category: Mapped[SourceCategory] = mapped_column(SourceCategory.pg_type("source_category"))
    title: Mapped[str]
    official_ref: Mapped[str | None]
    source_rank: Mapped[SourceRank] = mapped_column(SourceRank.pg_type("source_rank"))
    license: Mapped[License] = mapped_column(
        License.pg_type("license"), server_default=text("'unknown'")
    )
    origin_url: Mapped[str | None]
    status: Mapped[RecordStatus] = mapped_column(
        RecordStatus.pg_type("record_status"), server_default=text("'draft'")
    )
    # null = shared KB (data-model.md §11); the org table and FK arrive later.
    org_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
    # Task 27b: the document as a whole (a mülga law, a repealed regulation); the loaders set it
    # from the record, everything else stays `bilinmiyor`.
    legal_status: Mapped[LegalStatus] = mapped_column(
        LegalStatus.pg_type("legal_status"), server_default=text("'bilinmiyor'")
    )


class IngestJob(UuidPkMixin, Base):
    """data-model.md §3."""

    __tablename__ = "ingest_job"

    org_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID | None]
    kind: Mapped[IngestKind] = mapped_column(IngestKind.pg_type("ingest_kind"))
    status: Mapped[IngestStatus] = mapped_column(
        IngestStatus.pg_type("ingest_status"), server_default=text("'queued'")
    )
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))


class IngestFile(UuidPkMixin, Base):
    """data-model.md §3. A file managed by the app (task 12) has a `storage_key`; the rows of the
    archive loaders (task 05) have none until the import of task 12c. sha256 is indexed for
    duplicate detection and unique among stored files: the loaders may hold the same content
    twice (journal reprints), the file store holds it once."""

    __tablename__ = "ingest_file"
    __table_args__ = (
        Index("ix_ingest_file_sha256", "sha256"),
        Index(
            "uq_ingest_file_sha256_stored",
            "sha256",
            unique=True,
            postgresql_where=text("storage_key IS NOT NULL"),
        ),
        # A file has at most one next version: the chain never branches.
        Index(
            "uq_ingest_file_supersedes_id",
            "supersedes_id",
            unique=True,
            postgresql_where=text("supersedes_id IS NOT NULL"),
        ),
        # What the worker claims and requeues; tiny next to the archive rows (all `done`).
        Index(
            "ix_ingest_file_scan_pending",
            "scan_status",
            postgresql_where=text("scan_status IN ('queued', 'running')"),
        ),
        # The "waiting for approval" list and its count; the archive rows are all approved.
        Index(
            "ix_ingest_file_review_pending",
            "review_status",
            postgresql_where=text("review_status = 'pending'"),
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingest_job.id"), index=True)
    path: Mapped[str]
    sha256: Mapped[str]
    mime: Mapped[str | None]
    detected_type: Mapped[str | None]
    size: Mapped[int] = mapped_column(BigInteger)
    error: Mapped[str | None]
    storage_key: Mapped[str | None]
    original_name: Mapped[str | None]
    doc_type: Mapped[DocumentType | None] = mapped_column(DocumentType.pg_type("document_type"))
    doc_date: Mapped[date | None]
    official_ref: Mapped[str | None]
    origin_url: Mapped[str | None]
    note: Mapped[str | None]
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.now())
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingest_file.id"))
    # 'done' for the rows the loaders write (they are parsed, not scanned); uploads say 'queued'.
    scan_status: Mapped[ScanStatus] = mapped_column(
        ScanStatus.pg_type("scan_status"), server_default=text("'done'")
    )
    scan_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    archived_at: Mapped[datetime | None]
    # Task 13. The rows that existed before it came from the folder tree of the system import and
    # were set to approved (`approved_by` NULL) by the migration; every insert names the status
    # (no default: a forgotten one fails instead of passing as approved). A pending file is never
    # a source (data-model.md).
    review_status: Mapped[ReviewStatus] = mapped_column(ReviewStatus.pg_type("review_status"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    approved_at: Mapped[datetime | None]
    title: Mapped[str | None]
    # Detected values per field with source and evidence; detection never writes the real fields.
    suggestions: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    matches: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class FileDeletion(UuidPkMixin, Base):
    """The trace of a deleted upload (task 13, md. 25): the row as it was, kept after the file
    is gone. `file_id` has no foreign key on purpose."""

    __tablename__ = "file_deletion"

    file_id: Mapped[uuid.UUID]
    sha256: Mapped[str]
    original_name: Mapped[str | None]
    doc_type: Mapped[DocumentType | None] = mapped_column(DocumentType.pg_type("document_type"))
    review_status: Mapped[ReviewStatus] = mapped_column(ReviewStatus.pg_type("review_status"))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    deleted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


# The `extraction.parser_name` of the decision, the statute and the genelge pipelines, and of the
# yönetmelik, tebliğ and genel yazı units (task 27b; genelges of that loader stay `admin_acts`).
PARSER_NAME = "decisions"
STATUTE_PARSER_NAME = "statutes"
ADMIN_ACT_PARSER_NAME = "admin_acts"
DOCUMENT_PARSER_NAME = "documents"


class Extraction(UuidPkMixin, Base):
    """data-model.md §3: raw parser output; copied to typed tables only after review."""

    __tablename__ = "extraction"

    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingest_file.id"), index=True)
    # Lets the review queue find pending extractions of an 'analyzed' source before any typed
    # row exists (data-model.md §4). Nullable: not every extraction is tied to a source yet.
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source.id"), index=True)
    parser_name: Mapped[str]
    parser_version: Mapped[str]
    extracted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    confidence: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    warnings: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    raw_text_ref: Mapped[str | None]

    # What the review queue filters and shows, cut out of `fields` (the decision text, ~25 KB
    # per row, stored out of line) when the row is written, so the queue never reads `fields`.
    # `decisions` extractions only; NULL for the others.
    court: Mapped[str | None] = mapped_column(Computed("fields ->> 'court'", persisted=True))
    chamber: Mapped[str | None] = mapped_column(Computed("fields ->> 'chamber'", persisted=True))
    esas_no: Mapped[str | None] = mapped_column(Computed("fields ->> 'esas_no'", persisted=True))
    karar_no: Mapped[str | None] = mapped_column(Computed("fields ->> 'karar_no'", persisted=True))
    decision_kind: Mapped[str | None] = mapped_column(
        Computed("fields ->> 'decision_kind'", persisted=True)
    )
    decision_date: Mapped[str | None] = mapped_column(
        Computed("fields ->> 'decision_date'", persisted=True)
    )
    journal_issue: Mapped[int | None] = mapped_column(
        Computed("(fields ->> 'journal_issue')::integer", persisted=True)
    )
    duplicate_group: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, Computed("fields -> 'duplicate_group'", persisted=True)
    )
    # The group's key as text: members of a group share it.
    duplicate_key: Mapped[str | None] = mapped_column(
        Computed("fields #>> '{duplicate_group,key}'", persisted=True)
    )

    __table_args__ = (
        Index(
            "ix_extraction_duplicate_key",
            "duplicate_key",
            postgresql_where=text("duplicate_key IS NOT NULL"),
        ),
    )


class Review(UuidPkMixin, Base):
    """data-model.md §3: human approval gate (§1 rule 4)."""

    __tablename__ = "review"

    extraction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extraction.id"), index=True)
    # The migration (0006) adds the FK NOT VALID: CLI reviews of task 05 may name a reviewer
    # that is no user; every new row must name one.
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"))
    decision: Mapped[ReviewDecision] = mapped_column(ReviewDecision.pg_type("review_decision"))
    edits: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    note: Mapped[str | None]
    reviewed_at: Mapped[datetime] = mapped_column(server_default=func.now())
