"""ORM / migration consistency checks that need no database."""

import importlib.util
from pathlib import Path
from types import ModuleType

from sqlalchemy import CheckConstraint

from app.models.chunk import SEARCHABLE, SEARCHABLE_INDEX_WHERE
from app.models.common import ENUM_TYPES, VALID_RANGE, Base
from app.models.user import USER_ROLE_TYPE, UserRole
from app.models.waitlist import WAITLIST_ENUM_TYPES

VERSIONS = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION = VERSIONS / "0002_kb_schema_v0_1.py"
USERS_MIGRATION = VERSIONS / "0005_users_and_sessions.py"
USER_ROLE_USER_MIGRATION = VERSIONS / "0015_user_role_user.py"
REVIEW_FK_MIGRATION = VERSIONS / "0006_review_reviewer_fk.py"
LOGIN_ATTEMPT_MIGRATION = VERSIONS / "0007_login_attempt.py"
EVIDENCE_MIGRATION = VERSIONS / "0008_statute_version_evidence.py"
REOPEN_MIGRATION = VERSIONS / "0009_review_decision_reopen.py"
FILE_STORE_MIGRATION = VERSIONS / "0010_ingest_file_store.py"
GORUS_MIGRATION = VERSIONS / "0011_document_type_gorus.py"
REVIEW_MIGRATION = VERSIONS / "0012_file_review.py"
CHUNK_MIGRATION = VERSIONS / "0014_chunk_search_index.py"
DOMAIN_MIGRATION = VERSIONS / "0022_decision_domain.py"
SEARCHABLE_MIGRATION = VERSIONS / "0023_chunk_searchable.py"
DOCUMENTS_MIGRATION = VERSIONS / "0024_documents_legal_status.py"
TERMS_MIGRATION = VERSIONS / "0025_user_terms_acceptance.py"
WAITLIST_MIGRATION = VERSIONS / "0026_waitlist_entry.py"
INVITE_MIGRATION = VERSIONS / "0027_user_invite.py"
# Tables created by later migrations (0004: decision_verification; 0005: users and sessions;
# 0007: login_attempt).
LATER_TABLES = {
    "chat_conversation",
    "chat_turn",
    "chat_feedback",
    "decision_verification",
    "app_user",
    "user_session",
    "login_attempt",
    "file_deletion",
    "journal_scan",
    "waitlist_entry",
    "user_invite",
}


def _load_migration(path: Path = MIGRATION) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"migration_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_enum_labels_match_migration() -> None:
    migration = _load_migration()
    orm = {name: tuple(m.value for m in cls) for name, cls in ENUM_TYPES.items()}
    # 0009 added the label 'reopen' to review_decision; 0010 created document_type and scan_status.
    # 0011 added the label 'gorus' to document_type (before 'diger' in the ORM, for reading).
    file_enums = _load_migration(FILE_STORE_MIGRATION).ENUMS
    documents = _load_migration(DOCUMENTS_MIGRATION)
    document_type = tuple(_load_migration(GORUS_MIGRATION).OLD_LABELS)
    assert document_type == file_enums["document_type"]
    expected = {
        **migration.ENUMS,
        "review_decision": (*migration.ENUMS["review_decision"], "reopen"),
        **file_enums,
        "document_type": (*document_type[:-1], "gorus", "diger"),
        "review_status": _load_migration(REVIEW_MIGRATION).REVIEW_STATUS,
        # 0022 created decision_domain (task 25b).
        "decision_domain": _load_migration(DOMAIN_MIGRATION).LABELS,
        # 0023 created confidence_band (task 27a).
        "confidence_band": _load_migration(SEARCHABLE_MIGRATION).BANDS,
        # 0024 added two source categories and created legal_status (task 27b).
        "source_category": (*migration.ENUMS["source_category"], *documents.NEW_CATEGORIES),
        "legal_status": documents.LEGAL_STATUSES,
    }
    assert orm == expected
    assert documents.OLD_CATEGORIES == migration.ENUMS["source_category"]
    assert _load_migration(REOPEN_MIGRATION).OLD_LABELS == migration.ENUMS["review_decision"]


def test_user_role_labels_match_migration() -> None:
    migration = _load_migration(USERS_MIGRATION)
    assert USER_ROLE_TYPE == "user_role"
    later = _load_migration(USER_ROLE_USER_MIGRATION)
    assert tuple(m.value for m in UserRole) == (*migration.USER_ROLES, "user")
    assert later.OLD_LABELS == migration.USER_ROLES


def test_tables_match_migration() -> None:
    migration = _load_migration()
    assert set(Base.metadata.tables) == set(migration.TABLES) | LATER_TABLES
    assert len(migration.TABLES) == 19


def test_user_tables_are_in_the_users_migration() -> None:
    migration = USERS_MIGRATION.read_text()
    for name in ("app_user", "user_session", "uq_app_user_email", "uq_user_session_token_hash"):
        assert f'"{name}"' in migration, name
    orm = {i.name for t in Base.metadata.tables.values() for i in t.indexes}
    assert "ix_user_session_user_id" in orm
    assert '"ix_user_session_user_id"' in migration


def test_login_attempt_table_and_indexes_are_in_orm_and_migration() -> None:
    migration = LOGIN_ATTEMPT_MIGRATION.read_text()
    table = Base.metadata.tables["login_attempt"]
    assert {c.name for c in table.columns} == {"id", "email", "ip", "succeeded", "attempted_at"}
    assert '"login_attempt"' in migration
    indexes = {i.name: [c.name for c in i.columns] for i in table.indexes}
    assert indexes == {
        "ix_login_attempt_email_attempted_at": ["email", "attempted_at"],
        "ix_login_attempt_ip_attempted_at": ["ip", "attempted_at"],
        "ix_login_attempt_attempted_at": ["attempted_at"],
    }
    for name in indexes:
        assert f'"{name}"' in migration, name


def test_review_reviewer_fk_is_in_orm_and_migration() -> None:
    name = "fk_review_reviewer_id_app_user"
    review = Base.metadata.tables["review"]
    assert name in {c.name for c in review.foreign_key_constraints}
    migration = REVIEW_FK_MIGRATION.read_text()
    assert name in migration
    assert "NOT VALID" in migration


def test_case_document_is_not_a_kb_table() -> None:
    assert "case_document" not in Base.metadata.tables


def test_every_version_table_has_valid_range_check() -> None:
    for name, table in Base.metadata.tables.items():
        if name.endswith("_version"):
            checks = {c.name for c in table.constraints if c.name}
            assert f"ck_{name}_valid_range" in checks, name


def test_valid_range_is_strict_and_matches_migration() -> None:
    assert _load_migration().VALID_RANGE == VALID_RANGE
    assert "<=" not in VALID_RANGE


def test_every_version_table_has_the_same_check_text() -> None:
    for name, table in Base.metadata.tables.items():
        if name.endswith("_version"):
            checks = {
                c.name: str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)
            }
            assert checks[f"ck_{name}_valid_range"] == VALID_RANGE, name


def test_no_overlap_on_the_three_exclusive_tables() -> None:
    expected = {"statute_article_version", "admin_act_version", "calc_parameter_version"}
    actual = {
        name
        for name, table in Base.metadata.tables.items()
        if f"ex_{name}_no_overlap" in {c.name for c in table.constraints}
    }
    assert actual == expected


def test_faz1_indexes_exist_in_orm_and_migration() -> None:
    migration = MIGRATION.read_text()
    literal = {
        "ix_decision_court_level_decision_date",
        "ix_chunk_version_id",
        "ix_statute_article_version_article_id",
        "ix_admin_act_version_act_id",
        "ix_ingest_file_job_id",
        "ix_extraction_file_id",
        "ix_extraction_source_id",
        "ix_review_extraction_id",
        "uq_statute_kind_number",
    }
    # created by the migration's _provenance_indexes() loop
    provenance = {
        f"ix_{table}_{column}"
        for table in ("decision", "statute_article_version", "calc_parameter_version")
        for column in ("source_id", "extraction_id", "review_id")
    }
    orm = {i.name for t in Base.metadata.tables.values() for i in t.indexes}
    assert (literal | provenance) <= orm
    assert all(f'"{name}"' in migration for name in literal)
    assert "uq_decision_court_bam_region_chamber_esas_no_karar_no_live" in orm
    assert "uq_decision_court_chamber_esas_no_karar_no_live" not in orm


def test_statute_version_evidence_columns_are_in_orm_and_migration() -> None:
    migration = _load_migration(EVIDENCE_MIGRATION)
    source = EVIDENCE_MIGRATION.read_text()
    table = Base.metadata.tables["statute_article_version"]
    new = {"evidence", "confidence", "warnings", "footnotes"}
    assert new <= {c.name for c in table.columns}
    assert all(f'"{name}"' in source for name in new)
    assert (migration.TABLE, migration.down_revision) == ("statute_article_version", "0007")
    checks = {c.name: str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)}
    assert migration.CHECK in checks
    assert (
        checks[migration.CHECK]
        == "confidence IN (" + ", ".join(f"'{b}'" for b in migration.BANDS) + ")"
    )
    for name in ("evidence", "warnings", "footnotes"):
        assert not table.columns[name].nullable, name
    assert table.columns["confidence"].nullable


def test_ingest_file_store_columns_and_indexes_are_in_orm_and_migration() -> None:
    migration = _load_migration(FILE_STORE_MIGRATION)
    source = FILE_STORE_MIGRATION.read_text()
    table = Base.metadata.tables["ingest_file"]
    new = {
        "storage_key",
        "original_name",
        "doc_type",
        "doc_date",
        "official_ref",
        "origin_url",
        "note",
        "uploaded_by",
        "uploaded_at",
        "supersedes_id",
        "scan_status",
        "scan_result",
        "archived_at",
    }
    assert new <= {c.name for c in table.columns}
    assert all(f'"{name}"' in source for name in new)
    assert (migration.TABLE, migration.down_revision) == ("ingest_file", "0009")
    indexes = {i.name for i in table.indexes}
    for name in (
        "uq_ingest_file_sha256_stored",
        "uq_ingest_file_supersedes_id",
        "ix_ingest_file_scan_pending",
    ):
        assert name in indexes
        assert f'"{name}"' in source
    # Old rows count as scanned; the ORM and the migration agree on it.
    assert str(table.columns["scan_status"].server_default.arg) == "'done'"  # type: ignore[union-attr]
    assert not table.columns["scan_status"].nullable


def test_file_review_columns_indexes_and_deletion_table_are_in_orm_and_migration() -> None:
    migration = _load_migration(REVIEW_MIGRATION)
    source = REVIEW_MIGRATION.read_text()
    table = Base.metadata.tables["ingest_file"]
    new = {"review_status", "approved_by", "approved_at", "title", "suggestions", "matches"}
    assert new <= {c.name for c in table.columns}
    assert all(f'"{name}"' in source for name in new)
    assert (migration.TABLE, migration.down_revision) == ("ingest_file", "0011")
    assert "ix_ingest_file_review_pending" in {i.name for i in table.indexes}
    assert '"ix_ingest_file_review_pending"' in source
    # Old rows were set to approved by the migration; no default is left, so a forgotten status
    # fails instead of passing as approved.
    assert table.columns["review_status"].server_default is None
    assert not table.columns["review_status"].nullable
    deletion = Base.metadata.tables["file_deletion"]
    assert {c.name for c in deletion.columns} == {
        "id",
        "file_id",
        "sha256",
        "original_name",
        "doc_type",
        "review_status",
        "deleted_by",
        "deleted_at",
        "snapshot",
    }
    assert not deletion.c.file_id.foreign_keys
    assert 'create_table(\n        "file_deletion"' in source


def test_the_detector_knows_the_document_types_of_the_enum() -> None:
    from app.models.common import DocumentType
    from hukuk_ingest.classify.evidence import DOC_TYPES

    assert DOC_TYPES == tuple(m.value for m in DocumentType)


def test_chunk_search_columns_and_indexes_are_in_orm_and_migration() -> None:
    migration = _load_migration(CHUNK_MIGRATION)
    source = CHUNK_MIGRATION.read_text()
    table = Base.metadata.tables["chunk"]
    assert (migration.revision, migration.down_revision) == ("0014", "0013")
    assert set(migration.NEW_COLUMNS) <= {c.name for c in table.columns}
    assert all(f'"{name}"' in source for name in migration.NEW_COLUMNS)
    for name in ("source_id", "text_hash", "title"):
        assert not table.columns[name].nullable, name
    for name in ("ref", "court_level", "doc_date", "valid_from", "valid_to"):
        assert table.columns[name].nullable, name
    indexes = {str(i.name): i for i in table.indexes}
    assert indexes["ix_chunk_source_id"].columns.keys() == ["source_id"]
    assert "ix_chunk_source_id" in source and "ix_chunk_embedding" in source
    assert "hnsw (embedding vector_cosine_ops)" in source


def test_chunk_review_columns_and_partial_index_are_in_orm_and_migration() -> None:
    migration = _load_migration(SEARCHABLE_MIGRATION)
    source = SEARCHABLE_MIGRATION.read_text()
    assert (migration.revision, migration.down_revision) == ("0023", "0022")
    table = Base.metadata.tables["chunk"]
    assert table.columns["band"].nullable
    computed = table.columns["searchable"].computed
    assert computed is not None and computed.persisted
    assert str(computed.sqltext) == SEARCHABLE == migration.SEARCHABLE
    indexes = {str(i.name): i for i in table.indexes}
    assert "ix_chunk_embedding" not in indexes
    embedding = indexes["ix_chunk_embedding_searchable"]
    options = embedding.dialect_options["postgresql"]
    assert options["using"] == "hnsw"
    assert options["ops"] == {"embedding": "vector_cosine_ops"}
    assert options["with"] == {"m": 16, "ef_construction": 64}
    assert str(options["where"]) == SEARCHABLE_INDEX_WHERE == migration.INDEX_WHERE
    assert "WITH (m = 16, ef_construction = 64)" in source


def test_source_legal_status_is_in_orm_and_migration() -> None:
    migration = _load_migration(DOCUMENTS_MIGRATION)
    source = DOCUMENTS_MIGRATION.read_text()
    assert (migration.revision, migration.down_revision) == ("0024", "0023")
    column = Base.metadata.tables["source"].columns["legal_status"]
    assert not column.nullable
    assert str(column.server_default.arg) == f"'{migration.DEFAULT_STATUS}'"  # type: ignore[union-attr]
    assert "legal_status legal_status NOT NULL" in source and "DEFAULT '{DEFAULT_STATUS}'" in source


def test_user_terms_columns_are_in_orm_and_migration() -> None:
    migration = _load_migration(TERMS_MIGRATION)
    source = TERMS_MIGRATION.read_text()
    assert (migration.revision, migration.down_revision) == ("0025", "0024")
    table = Base.metadata.tables["app_user"]
    assert set(migration.NEW_COLUMNS) <= {c.name for c in table.columns}
    assert all(f'"{name}"' in source for name in migration.NEW_COLUMNS)
    for name in migration.NEW_COLUMNS:
        assert table.columns[name].nullable, name
        assert table.columns[name].server_default is None, name


def test_chat_tables_columns_and_checks_match_migration() -> None:
    migration = _load_migration(VERSIONS / "0016_chat.py")
    assert (migration.revision, migration.down_revision) == ("0016", "0015")
    source = "".join(
        (VERSIONS / name).read_text()
        for name in (
            "0016_chat.py",
            "0017_chat_delivery.py",
            "0018_chat_turn_request_id.py",
            "0020_chat_pin_title.py",
        )
    )
    delivery_migration = _load_migration(VERSIONS / "0017_chat_delivery.py")
    assert (delivery_migration.revision, delivery_migration.down_revision) == ("0017", "0016")
    request_migration = _load_migration(VERSIONS / "0018_chat_turn_request_id.py")
    assert (request_migration.revision, request_migration.down_revision) == ("0018", "0017")
    pin_migration = _load_migration(VERSIONS / "0020_chat_pin_title.py")
    assert (pin_migration.revision, pin_migration.down_revision) == ("0020", "0019")
    for name in ("chat_conversation", "chat_turn", "chat_feedback"):
        table = Base.metadata.tables[name]
        assert f'"{name}"' in source
        assert all(f'"{c.name}"' in source for c in table.columns)
        assert all(
            str(c.name) in source for c in table.constraints if isinstance(c, CheckConstraint)
        )


def test_journal_scan_table_checks_and_indexes_match_migration() -> None:
    migration = _load_migration(VERSIONS / "0019_journal_scan.py")
    assert (migration.revision, migration.down_revision) == ("0019", "0018")
    source = (VERSIONS / "0019_journal_scan.py").read_text()
    table = Base.metadata.tables["journal_scan"]
    assert '"journal_scan"' in source
    assert all(f'"{c.name}"' in source for c in table.columns)
    assert all(str(c.name) in source for c in table.constraints if isinstance(c, CheckConstraint))
    assert all(str(i.name) in source for i in table.indexes)


def test_waitlist_entry_table_enums_and_indexes_match_migration() -> None:
    migration = _load_migration(WAITLIST_MIGRATION)
    source = WAITLIST_MIGRATION.read_text()
    assert (migration.revision, migration.down_revision) == ("0026", "0025")
    orm = {name: tuple(m.value for m in cls) for name, cls in WAITLIST_ENUM_TYPES.items()}
    assert orm == migration.ENUMS
    table = Base.metadata.tables["waitlist_entry"]
    assert all(f'"{c.name}"' in source for c in table.columns)
    assert {c.name for c in table.columns if not c.nullable} == {
        "id",
        "full_name",
        "email",
        "profession",
        "city",
        "consent_version",
        "consented_at",
        "created_at",
        "status",
    }
    assert table.columns["ip_hash"].nullable
    assert str(table.columns["status"].server_default.arg) == "'new'"  # type: ignore[union-attr]
    assert {tuple(c.name for c in i.columns) for i in table.indexes} == {
        ("ip_hash", "created_at"),
        ("created_at",),
    }
    assert table.columns["email"].unique
    assert '"uq_waitlist_entry_email"' in source


def test_user_invite_table_and_indexes_match_migration() -> None:
    source = INVITE_MIGRATION.read_text()
    migration = _load_migration(INVITE_MIGRATION)
    assert (migration.revision, migration.down_revision) == ("0027", "0026")
    table = Base.metadata.tables["user_invite"]
    assert all(f'"{c.name}"' in source for c in table.columns)
    assert {c.name for c in table.columns if not c.nullable} == {
        "id",
        "user_id",
        "token_hash",
        "created_by",
        "created_at",
        "expires_at",
        "failed_attempts",
    }
    assert table.columns["used_at"].nullable
    assert table.columns["revoked_at"].nullable
    assert str(table.columns["failed_attempts"].server_default.arg) == "0"  # type: ignore[union-attr]
    assert table.columns["token_hash"].unique
    assert {tuple(c.name for c in i.columns) for i in table.indexes} == {
        ("user_id",),
        ("created_by",),
    }
    for name in (
        "uq_user_invite_token_hash",
        "fk_user_invite_created_by_app_user",
        "ix_user_invite_user_id",
        "ix_user_invite_created_by",
    ):
        assert f'"{name}"' in source, name
