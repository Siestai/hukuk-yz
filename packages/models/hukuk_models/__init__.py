import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from hukuk_models.document_kunye import DocumentKind


class HealthResponse(BaseModel):
    status: str


class ErrorCode(StrEnum):
    """Every error the API returns, by a stable code; the UI translates it (docs/decisions.md,
    2026-10-03). The values are the wire format: add, never rename."""

    unauthorized = "unauthorized"
    forbidden = "forbidden"
    unsupported_media_type = "unsupported_media_type"
    validation_error = "validation_error"  # params: fields
    not_found = "not_found"
    method_not_allowed = "method_not_allowed"
    extraction_not_found = "extraction_not_found"
    # the source is no longer pending, or the extraction is not the newest of its source
    review_conflict = "review_conflict"
    decision_conflict = "decision_conflict"  # params: decision_id
    bulk_count_changed = "bulk_count_changed"  # params: total, expected
    bulk_band_not_allowed = "bulk_band_not_allowed"
    too_many_attempts = "too_many_attempts"  # params: retry_after (seconds)
    file_not_found = "file_not_found"
    file_not_previewable = "file_not_previewable"
    statute_not_found = "statute_not_found"  # params: number
    invalid_file = "invalid_file"  # an empty upload, a missing file part or a bad file name
    duplicate_file = "duplicate_file"  # params: file_id, archived
    file_too_large = "file_too_large"  # params: max_bytes
    unsupported_file_type = "unsupported_file_type"
    file_store_unavailable = "file_store_unavailable"
    # a new version of a file that has a newer one already, or of an archived file
    file_version_conflict = "file_version_conflict"
    scan_in_progress = "scan_in_progress"  # a rescan of a file that is being scanned now
    file_not_pending = "file_not_pending"  # approving a file that is approved already
    file_not_approved = "file_not_approved"  # taking the approval from a pending file
    file_approved = "file_approved"  # deleting an approved file: its approval goes first
    file_has_newer_version = (
        "file_has_newer_version"  # un-approving / deleting a file with a next version
    )
    file_processed = "file_processed"  # deleting a file the knowledge base has been built from
    invalid_date = "invalid_date"  # params: field
    chat_daily_limit = "chat_daily_limit"
    # a `user` account that has not accepted the current terms asks a question (task 32)
    terms_not_accepted = "terms_not_accepted"
    # accepting a terms version that is not the current one (the page is out of date)
    terms_version_mismatch = "terms_version_mismatch"
    pin_limit = "pin_limit"  # pinning a fourth conversation
    waitlist_closed = "waitlist_closed"  # the waitlist form is off (WAITLIST_OPEN)
    waitlist_rate_limited = "waitlist_rate_limited"  # params: retry_after (seconds)
    # the privacy-notice version of the form is not the current one (the page is out of date)
    waitlist_version_mismatch = "waitlist_version_mismatch"
    # an invitation link that does not work: unknown, expired, used or revoked (never told apart)
    invite_invalid = "invite_invalid"
    # a new link for an account that has its password already, or is switched off (task 36)
    invite_not_applicable = "invite_not_applicable"
    cannot_deactivate_self = "cannot_deactivate_self"
    # the only active admin cannot be switched off: nobody could sign in to the dashboard (task 36)
    last_admin = "last_admin"
    chat_unavailable = "chat_unavailable"  # no chat backend is configured (CHAT_BACKEND)
    # the fixture backend knows only the hand-made questions of eval/fixtures
    chat_no_fixture = "chat_no_fixture"
    clarification_not_pending = "clarification_not_pending"  # answers or skip with no open question
    # the agent could not give an answer whose sources it could verify (md. 25); the stream ends
    # with this error and `done`
    answer_not_verified = "answer_not_verified"
    http_error = "http_error"  # a framework error with no code of its own (e.g. 400, 413)
    internal_error = "internal_error"


class ErrorBody(BaseModel):
    """`params` carries the values the translated message interpolates; no prose."""

    code: ErrorCode
    params: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorBody


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class AcceptTermsRequest(BaseModel):
    version: str = Field(max_length=100)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: Literal["admin", "reviewer", "user"]
    terms_accepted_at: datetime | None
    terms_version: str | None
    # The `TERMS_VERSION` the client must send to `/auth/accept-terms`.
    terms_current_version: str
    # True when the stored version is not the current `TERMS_VERSION` (task 32); computed once,
    # in `app.auth`.
    terms_required: bool


Band = Literal["high", "medium", "low"]
SourceStatus = Literal[
    "draft",
    "analyzed",
    "approved",
    "published",
    "superseded",
    "withdrawn",
    "failed",
    "rejected",
]


class ReviewFilters(BaseModel):
    """Queue filters shared by the list query string and the bulk-approve body (`band` apart)."""

    court: str | None = None
    reason: str | None = None
    journal_issue: int | None = None
    q: str | None = None


class RelatedArticle(BaseModel):
    """One entry of `related_articles`, as the parser writes it: `statute` is the law number
    (None when the label could not be mapped), `articles` the article numbers as printed
    ("18", "17/3"), `raw` the line it came from ("" for an entry added by hand)."""

    model_config = ConfigDict(extra="forbid")

    statute: int | None
    label: str
    articles: list[str]
    raw: str


NonEmptyText = Annotated[str, StringConstraints(min_length=1)]
IsoDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class DecisionEdits(BaseModel):
    """The `fields` a reviewer may correct, each optional but never null; `full_text` and
    `editorial_summary` are not among them. Enum values mirror the schema enums of the app
    (checked by its tests)."""

    model_config = ConfigDict(extra="forbid")

    court: (
        Literal[
            "aym", "yargitay", "danistay", "bam", "bim", "ilk_derece", "aihm", "abad", "foreign"
        ]
        | None
    ) = None
    court_level: (
        Literal["aym", "ibk", "hgk_iddk", "daire", "bam_bim", "ilk_derece", "international"] | None
    ) = None
    chamber: str | None = None
    source_chamber: str | None = None
    bam_region: str | None = None
    decision_kind: str | None = None
    esas_no: NonEmptyText | None = None
    karar_no: NonEmptyText | None = None
    decision_date: IsoDate | None = None
    jurisdiction: Literal["adli", "idari"] | None = None
    related_articles: list[RelatedArticle] | None = None
    keywords: list[str] | None = None
    outcome: (
        Literal["bozma", "onama", "duzelterek_onama", "kabul", "red", "ihlal", "ihlal_yok"] | None
    ) = None
    text_completeness: Literal["full", "excerpt", "summary_only"] | None = None

    @field_validator("decision_date")
    @classmethod
    def _real_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)  # 2019-02-30 is not a date
        return value

    @model_validator(mode="after")
    def _no_nulls(self) -> Self:
        if nulls := [name for name in self.model_fields_set if getattr(self, name) is None]:
            raise ValueError(f"edits must not be null: {', '.join(sorted(nulls))}")
        return self


class ReviewActionRequest(BaseModel):
    action: Literal["approve", "edit", "reject", "reopen"]
    edits: DecisionEdits | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _required_parts(self) -> Self:
        if self.action == "edit" and not (self.edits and self.edits.model_fields_set):
            raise ValueError("edits are required for action 'edit'")
        if self.action != "edit" and self.edits is not None:
            raise ValueError(f"edits are only for action 'edit', not '{self.action}'")
        if self.action == "reject" and not (self.note and self.note.strip()):
            raise ValueError("note is required for action 'reject'")
        return self


class ReviewActionResponse(BaseModel):
    review_id: uuid.UUID
    decision_id: uuid.UUID | None
    source_status: SourceStatus


class BulkApproveRequest(BaseModel):
    # Only "high" is accepted; the endpoint answers any other band with `bulk_band_not_allowed`.
    band: Band
    filters: ReviewFilters = ReviewFilters()
    expected_count: int = Field(ge=0)
    limit: int = Field(default=100, ge=1, le=100)
    # sha256 of the last record of the previous call (its `next_cursor`); the run goes in sha256
    # order, so a record that stays in the queue (a conflict) is passed, not met again.
    # `expected_count` counts the matching records after it.
    cursor: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class BulkFailure(BaseModel):
    extraction_id: uuid.UUID
    reason: str


class BulkApproveResponse(BaseModel):
    published: int
    conflicts: list[uuid.UUID]
    failed: list[BulkFailure]
    remaining: int  # matching records after `next_cursor`
    next_cursor: str | None  # None when nothing remains


ListStatus = Literal["pending", "approved", "rejected", "all"]
ReviewDecisionName = Literal["approve", "edit", "reject", "reopen"]
# Where a queued decision came from: the weekly journal scan, an upload, the first archive load.
Origin = Literal["journal_scan", "upload", "archive"]


class ReviewListItem(BaseModel):
    """A queue row. `source_status` is the status of the decision's source. The last-review
    fields are None for a decision never reviewed (a reopened one carries its `reopen`); `note`
    is the reason of a rejection and None for any other review."""

    extraction_id: uuid.UUID
    source_id: uuid.UUID
    source_status: SourceStatus
    title: str
    court: str
    chamber: str
    esas_no: str
    karar_no: str
    decision_kind: str | None
    decision_date: str
    journal_issue: int | None
    band: Band
    score: int
    reasons: list[str]
    duplicate_group: dict[str, Any] | None
    reviewed_at: datetime | None = None
    reviewer_name: str | None = None  # None too when the reviewer has no user row
    review_decision: ReviewDecisionName | None = None
    note: str | None = None
    origin: Origin
    origin_url: str | None = None  # the PDF address, for a journal scan
    scanned_at: datetime | None = None  # when the scan downloaded it


class ReviewListResponse(BaseModel):
    total: int
    items: list[ReviewListItem]


class ReasonCount(BaseModel):
    reason: str
    count: int


class ReviewSummary(BaseModel):
    by_band: dict[Band, int]
    by_court: dict[str, int]
    top_reasons: list[ReasonCount]
    approved: int
    rejected: int


class Confidence(BaseModel):
    score: int
    band: Band
    reasons: list[str]


class DuplicateOut(BaseModel):
    extraction_id: uuid.UUID
    band: Band
    score: int
    text_length: int


class ReviewOut(BaseModel):
    id: uuid.UUID
    reviewer_id: uuid.UUID
    reviewer_name: str | None  # None: the reviewer has no user row (reviews of the task-05 CLI)
    decision: ReviewDecisionName
    edits: dict[str, Any] | None
    note: str | None
    reviewed_at: datetime


class ReviewDetail(BaseModel):
    extraction_id: uuid.UUID
    source_id: uuid.UUID
    source_status: SourceStatus
    title: str
    fields: dict[str, Any]  # the extraction's fields with the reviewers' edits laid over them
    edited_fields: list[str]  # the names in `fields` that come from an edit
    warnings: list[str]
    confidence: Confidence
    raw_text_ref: str | None
    pdf: Literal["available", "missing", "not_previewable"]
    duplicates: list[DuplicateOut]
    reviews: list[ReviewOut]
    origin: Origin
    origin_url: str | None = None
    scanned_at: datetime | None = None
    journal: dict[str, Any] | None = None  # {issue_no, post_id, page_url, pdf_url} of a scan


ArticleStatus = Literal["found", "gap", "not_in_force", "unknown_article"]


class ArticleVersionOut(BaseModel):
    id: uuid.UUID | None = None
    text: str
    heading: str | None
    valid_from: date
    valid_to: date | None  # None: still in force
    change_kind: Literal["original", "amended", "repealed", "added"]
    amending_ref: str | None
    evidence: dict[str, Any]
    confidence: Band | None
    footnotes: list[Any]
    warnings: list[str]


Day = date  # `KnownAmendment.date` shadows the type inside its class body


class KnownAmendment(BaseModel):
    law: str
    date: Day
    kind: str
    scope: str


class ArticleGapOut(BaseModel):
    """An interval with no text on file. It names the amendments that are known to fall in it
    and never carries article text (md. 25: a gap cannot be cited)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date | None = Field(alias="from")  # None: from the statute's own entry into force
    to: date
    reason: str
    known_amendments: list[KnownAmendment]


class ArticleAsOf(BaseModel):
    """What a published article said on a date (task 11b). Only fields that apply to the status
    are present: `version` for found / repealed, `gap` for gap, `reason` for unknown_article
    (`not_published`) and for a repealed article (`repealed`)."""

    status: ArticleStatus
    reason: Literal["repealed", "not_published"] | None = None
    version: ArticleVersionOut | None = None
    gap: ArticleGapOut | None = None
    # `stale`: the date is after the newest snapshot, so the text may have been amended since.
    latest_snapshot_date: date | None = None
    stale: bool | None = None
    confidence: Band | None = None
    # `analyzed`: read from an extraction no reviewer has approved yet (test sources, decision
    # K1), in the review-queue confidence `band` given next to it; show it as "not approved".
    # Absent when no record was read (`unknown_article`); `band` is absent for `approved`.
    review_status: Literal["approved", "analyzed"] | None = None
    band: Band | None = None
    # The extraction an `analyzed` article was read from: the record to cite and to open, since
    # there is no published `version.id`. Absent for `approved`.
    extraction_id: uuid.UUID | None = None


# --- statute article review (task 11c-1) -------------------------------------------------------

StatuteArticleStatus = Literal["pending", "approved", "rejected", "superseded"]


class StatuteReviewListItem(BaseModel):
    """A queue row: the newest extraction of one article. `status` is `pending`, `approved`
    (live) or `rejected` here."""

    extraction_id: uuid.UUID
    source_id: uuid.UUID
    statute_number: str
    article_no: str
    ordinal: int
    heading: str | None
    band: Band
    reasons: list[str]
    version_count: int
    gap_count: int
    latest_snapshot_date: date
    status: StatuteArticleStatus


class StatuteReviewListResponse(BaseModel):
    total: int
    items: list[StatuteReviewListItem]


class StatuteSummaryRow(BaseModel):
    statute_number: str
    band: Band
    status: Literal["pending", "approved", "rejected"]
    count: int


class StatuteReviewSummary(BaseModel):
    """Only the combinations that occur have a row."""

    items: list[StatuteSummaryRow]


class StatuteBulkApproveRequest(BaseModel):
    """Same contract as `BulkApproveRequest`; the cursor is the id of the last article of the
    previous call (`next_cursor`), the run goes in id order."""

    band: Band  # only "high" is accepted, as for decisions
    statute: str | None = None
    expected_count: int = Field(ge=0)
    limit: int = Field(default=100, ge=1, le=100)
    cursor: uuid.UUID | None = None


class StatuteReviewActionRequest(BaseModel):
    """No edits: a timeline is not edited on screen, a wrong one is rejected."""

    action: Literal["approve", "reject"]
    note: str | None = None

    @model_validator(mode="after")
    def _note_for_reject(self) -> Self:
        if self.action == "reject" and not (self.note and self.note.strip()):
            raise ValueError("note is required for action 'reject'")
        return self


class StatuteReviewActionResponse(BaseModel):
    review_id: uuid.UUID
    article_id: uuid.UUID | None  # the published article; None for a rejection
    source_status: SourceStatus


class StatuteSnapshotOut(BaseModel):
    file_name: str
    date: Day | None


class TimelineVersion(ArticleVersionOut):
    kind: Literal["version"]


class TimelineGap(ArticleGapOut):
    """A gap entry has no text field."""

    kind: Literal["gap"]


TimelineEntry = Annotated[TimelineVersion | TimelineGap, Field(discriminator="kind")]


class StatuteReviewDetail(BaseModel):
    extraction_id: uuid.UUID
    source_id: uuid.UUID
    source_status: SourceStatus
    statute_number: str
    statute_title: str
    article_no: str
    ordinal: int
    heading: str | None
    status: StatuteArticleStatus
    band: Band
    reasons: list[str]
    warnings: list[str]
    timeline: list[TimelineEntry]
    snapshots: list[StatuteSnapshotOut]
    latest_snapshot_date: date
    reviews: list[ReviewOut]
    # The extraction whose versions are live for this article, when it is another one.
    live_extraction_id: uuid.UUID | None


DocType = Literal[
    "kanun",
    "cbk",
    "yonetmelik",
    "teblig",
    "genelge",
    "genel_yazi",
    "ic_emri",
    "karar",
    "kitap",
    "hesap_tablosu",
    "gorus",
    "diger",
]
ScanState = Literal["queued", "running", "done", "needs_ocr", "unsupported", "failed"]
ReviewState = Literal["pending", "approved"]


class FileFields(BaseModel):
    """The form fields of an upload (`POST /files`, `POST /files/{id}/versions`), all optional:
    what is left out is detected and confirmed at the approval. Empty fields of a form count as
    absent."""

    doc_type: DocType | None = None
    doc_date: date | None = None  # publication or signature date of the document
    official_ref: Annotated[str, StringConstraints(max_length=200)] | None = None  # e.g. "2020/39"
    origin_url: Annotated[str, StringConstraints(max_length=2000)] | None = None
    note: Annotated[str, StringConstraints(max_length=2000)] | None = None


class FileOut(BaseModel):
    """A file record. `original_name` is None for the rows of the archive loaders until their
    import (task 12c). `scan_result` is the worker's outcome: detected type, pages, text length,
    `ocr_used`, warnings, `error`."""

    id: uuid.UUID
    original_name: str | None
    sha256: str
    size: int
    detected_type: str | None
    doc_type: DocType | None
    doc_date: date | None
    official_ref: str | None
    origin_url: str | None
    note: str | None
    uploaded_by_id: uuid.UUID | None
    uploaded_by_name: str | None
    uploaded_at: datetime
    supersedes_id: uuid.UUID | None
    scan_status: ScanState
    scan_result: dict[str, Any] | None
    archived_at: datetime | None
    review_status: ReviewState
    approved_by_id: uuid.UUID | None  # None on an approved file: the system import
    approved_at: datetime | None
    title: str | None
    # Per field `{"value", "source": "rule" | "llm" | "user", "evidence": {...} | None}`; a field
    # nothing was found for is absent. A `user` entry whose value differs from what the detection
    # found carries that entry beside it as `detected`.
    suggestions: dict[str, Any] | None
    # `{"previous_version": {"file_id", "reason"} | None, "similar": [{file_id, score, reason}]}`
    matches: dict[str, Any] | None


class FileApproval(BaseModel):
    """The final fields of a file, from the approval screen. `doc_type` is required. Every other
    field is written as sent (left out = empty), except `supersedes_id`: left out keeps the
    version the file was uploaded as, null makes it a document of its own."""

    doc_type: DocType
    doc_date: date | None = None
    official_ref: Annotated[str, StringConstraints(max_length=200)] | None = None
    title: Annotated[str, StringConstraints(max_length=500)] | None = None
    origin_url: Annotated[str, StringConstraints(max_length=2000)] | None = None
    note: Annotated[str, StringConstraints(max_length=2000)] | None = None
    supersedes_id: uuid.UUID | None = None

    @field_validator("official_ref", "title", "origin_url", "note", mode="before")
    @classmethod
    def _blank_is_empty(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class FileListItem(FileOut):
    version_count: int


class FileListResponse(BaseModel):
    items: list[FileListItem]
    next_cursor: str | None  # None on the last page


class FileCount(BaseModel):
    count: int


class FileDetail(FileOut):
    versions: list[FileOut]  # the whole chain, oldest to newest, this record included


# --- knowledge-base search (task 14) -----------------------------------------------------------

KbCategory = Literal[
    "statute",
    "treaty",
    "decision",
    "admin_act",
    "collective_agreement",
    "doctrine",
    "calc",
    "regulation",
    "general_letter",
]
# The categories of a grouped search, each its own list with its own quota (md. 28; task 27c: a
# document type is its own list, a new type never enters another type's list), in K10 order:
# kanun, yönetmelik / tebliğ, genelge, genel yazı; the decisions apart, last.
KB_GROUP_CATEGORIES: tuple[str, ...] = (
    "statute",
    "regulation",
    "admin_act",
    "general_letter",
    "decision",
)
# The lists of a grouped search's flat `results`, in the order they were introduced (task 27e: a
# new list is appended, so a reader of the first ones is not moved): statute, admin_act and
# decision (task 25b), regulation and general_letter (task 27c), statute_related (task 27e); the
# lists of the laws named (`statute:<number>`, `hukuk_models.statute_groups`) come after them.
KB_RESULT_ORDER: tuple[str, ...] = (
    "statute",
    "admin_act",
    "decision",
    "regulation",
    "general_letter",
    "statute_related",
)
# The kind of a unit of a document or genelge (task 27c): yönetmelik and tebliğ are `regulation`,
# genel yazı `general_letter`, genelge, iç emri and talimat `admin_act`.
SourceKind = Literal["yonetmelik", "teblig", "genel_yazi", "genelge", "ic_emri", "talimat"]
# Whether a whole document is in force (task 27b): only from an explicit statement in the file.
LegalStatus = Literal["yururlukte", "mulga", "bilinmiyor"]
KbCourtLevel = Literal["aym", "ibk", "hgk_iddk", "daire", "bam_bim", "ilk_derece", "international"]
KbDomain = Literal["sosyal_guvenlik", "is_hukuku", "karma", "bilinmiyor"]
VerificationStatus = Literal[
    "unverified", "verified_official", "verified_uyap", "mismatch", "not_in_source"
]


class KbSearchMatch(BaseModel):
    """A chunk that matched, with its place in the record's text (`text[char_start:char_end]`).
    A chunk whose license is `internal_only` is never listed."""

    chunk_id: uuid.UUID
    text: str
    char_start: int
    char_end: int


class KbSearchResult(BaseModel):
    """One record: a decision, or one version of a statute article. `score` is the best chunk's.
    `review_status` is `analyzed` for a record no reviewer has approved yet (show it as "not
    approved"). `verification` is the decision's (null for a statute); `valid_from` / `valid_to`
    the statute version's validity (null for a decision)."""

    source_id: uuid.UUID
    parent_id: uuid.UUID
    version_id: uuid.UUID | None = None
    category: KbCategory
    title: str
    ref: str | None = None
    review_status: Literal["approved", "analyzed"]
    # The review-queue confidence band of an `analyzed` record; null for an approved one.
    band: Band | None = None
    verification: VerificationStatus | None = None
    # A decision's field of law (task 25b); null for any other record.
    domain: KbDomain | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    # Task 27b: the source's document legal status; and for a unit of a yönetmelik, tebliğ, genel
    # yazı or genelge not yet approved, the sha256 of its file and the unit ("m.4", "b.2").
    legal_status: LegalStatus = "bilinmiyor"
    file_sha256: str | None = None
    unit: str | None = None
    # Task 27c: the kind of a document unit or genelge section (`SourceKind`); null for a statute
    # or a decision, whose category is their kind.
    kind: SourceKind | None = None
    score: float
    matches: list[KbSearchMatch]


class KbSearchResponse(BaseModel):
    """`mode` is `fulltext` when the query could not be embedded (no key, or the embedding
    service failed): the ranking then comes from the text index alone."""

    mode: Literal["hybrid", "fulltext"]
    results: list[KbSearchResult]
    # Only with `group_by_category=true` (task 25b): the records of each searched list, best
    # first, one per künye, within that list's quota. A list is a category, or a list of laws
    # (task 27e): `statute` the core laws, `statute_related` the others, `statute:<number>` a law
    # named that is not core; their hits all have the category `statute`. `results` is these lists
    # one after the other in `KB_RESULT_ORDER`, then the named laws' lists (as are the keys here).
    groups: dict[str, list[KbSearchResult]] | None = None


# --- genelge sections (handoff 2026-11-22, A3) --------------------------------------------------


class AdminActSectionVersionOut(BaseModel):
    text: str
    heading: str | None
    valid_from: date | None
    valid_to: date | None  # None: no later wording is on file
    change_kind: Literal["original", "amended", "repealed", "added"]
    amendments: list[dict[str, Any]]  # the notes in the text: kind, date, ref


class AdminActSectionGapOut(BaseModel):
    """An interval with no text on file: the section was amended and only its present wording is
    known. It never carries text (md. 25: a gap cannot be cited)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date | None = Field(alias="from")
    to: date
    reason: str


class AdminActSectionAsOf(BaseModel):
    """What a genelge section said on a date. Only fields that apply to the status are present:
    `version` for found / repealed, `gap` for gap, `reason` for unknown_section
    (`not_published`) and for a repealed section (`repealed`); the rest describe the section
    whenever it was readable."""

    status: Literal["found", "gap", "not_in_force", "unknown_section"]
    reason: Literal["repealed", "not_published"] | None = None
    ref: str | None = None  # "2020/8"
    section_no: str | None = None
    citation: str | None = None  # "2020/8 m.2.6.2.5"
    title: str | None = None
    legal_status: LegalStatus | None = None  # of the genelge as a whole (task 27b)
    version: AdminActSectionVersionOut | None = None
    gap: AdminActSectionGapOut | None = None
    children: list[str] | None = None  # the sections under this heading
    # `stale`: the date is after the newest date the file itself shows, so the text may have
    # been amended since.
    latest_snapshot_date: date | None = None
    stale: bool | None = None
    review_status: Literal["approved", "analyzed"] | None = None
    band: Band | None = None
    warnings: list[str] | None = None
    source_id: uuid.UUID | None = None
    extraction_id: uuid.UUID | None = None


class AdminActSectionItem(BaseModel):
    """A readable section in the list of a genelge."""

    section_no: str
    heading: str
    citation: str  # "2020/8 m.2.6.2.5"
    children: list[str]
    review_status: Literal["approved", "analyzed"]
    band: Band
    extraction_id: uuid.UUID


class AdminActSections(BaseModel):
    """The readable sections of a genelge in document order: what a künye without a section
    ("2020/8") resolves to."""

    ref: str
    title: str
    legal_status: LegalStatus = "bilinmiyor"
    sections: list[AdminActSectionItem]


# --- yönetmelik, tebliğ, genel yazı units (task 27b) ----------------------------------------------


class DocumentUnitAsOf(BaseModel):
    """A unit of a yönetmelik, tebliğ or genel yazı for a date. `found` carries the text;
    `not_in_force` is a date before the document's own (its `doc_date`; a document without one is
    never before a date); `unknown_unit` (`reason` `not_published`) is a unit that is not
    readable: not in the newest load, its band not readable, `low`, or rejected."""

    status: Literal["found", "not_in_force", "unknown_unit"]
    reason: Literal["not_published"] | None = None
    key: str | None = None  # "yonetmelik-yillik-ucretli-izin-yonetmeligi"
    unit: str | None = None  # "m.4", "b.2", "1.1", "m.4/2"
    citation: str | None = None  # "<key> <unit>": the künye
    label: str | None = None  # "Yıllık Ücretli İzin Yönetmeliği m.4"
    title: str | None = None
    kind: DocumentKind | None = None
    category: Literal["regulation", "general_letter"] | None = None
    legal_status: LegalStatus | None = None
    doc_date: date | None = None  # RG date of a regulation, the date of a letter
    heading: str | None = None
    text: str | None = None
    review_status: Literal["approved", "analyzed"] | None = None
    band: Band | None = None
    warnings: list[str] | None = None
    file_sha256: str | None = None
    source_id: uuid.UUID | None = None
    extraction_id: uuid.UUID | None = None


class DocumentUnitItem(BaseModel):
    unit: str
    heading: str
    citation: str
    label: str
    review_status: Literal["approved", "analyzed"]
    band: Band
    extraction_id: uuid.UUID


class DocumentUnits(BaseModel):
    """The readable units of a document in order: what a künye without a unit resolves to."""

    key: str
    title: str
    kind: DocumentKind
    category: Literal["regulation", "general_letter"]
    legal_status: LegalStatus
    doc_date: date | None = None
    units: list[DocumentUnitItem]
