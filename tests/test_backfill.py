from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.ingestion.backfill import enqueue_backfill
from app.storage.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)


def create_version(session, processing_status="pending", is_deleted=False):
    source = KnowledgeSource(
        name=f"Backfill Source {uuid4()}",
        source_type="filesystem",
        base_uri="file:///test/backfill",
    )
    session.add(source)
    session.flush()

    document = Document(
        source_id=source.id,
        external_id="BACKFILL-001",
        title="Backfill Test Document",
        source_uri="file:///test/backfill/doc.md",
        department="IT",
        is_deleted=is_deleted,
    )
    session.add(document)
    session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        content_hash="c" * 64,
        mime_type="text/markdown",
        source_updated_at=datetime.now(UTC),
        processing_status=processing_status,
    )
    session.add(version)
    session.flush()

    return version


def jobs_for(session, version):
    return session.scalars(
        select(IngestionJob).where(IngestionJob.document_version_id == version.id)
    ).all()


def test_enqueues_pending_version_with_pinned_target(db_session):
    version = create_version(db_session)

    enqueue_backfill(db_session, target_stage="parsed")

    jobs = jobs_for(db_session, version)
    assert len(jobs) == 1
    assert jobs[0].status == "pending"
    assert jobs[0].target_stage == "parsed"


def test_backfill_is_idempotent(db_session):
    version = create_version(db_session)

    enqueue_backfill(db_session, target_stage="parsed")
    second = enqueue_backfill(db_session, target_stage="parsed")

    assert len(jobs_for(db_session, version)) == 1
    assert second["enqueued"] == 0


def test_skips_versions_already_at_target(db_session):
    version = create_version(db_session, processing_status="parsed")

    enqueue_backfill(db_session, target_stage="parsed")

    assert jobs_for(db_session, version) == []


def test_skips_failed_versions_unless_requested(db_session):
    version = create_version(db_session, processing_status="failed")

    enqueue_backfill(db_session, target_stage="parsed")
    assert jobs_for(db_session, version) == []

    enqueue_backfill(db_session, target_stage="parsed", include_failed=True)
    assert len(jobs_for(db_session, version)) == 1


def test_skips_deleted_documents(db_session):
    version = create_version(db_session, is_deleted=True)

    enqueue_backfill(db_session, target_stage="parsed")

    assert jobs_for(db_session, version) == []


def test_new_job_allowed_after_previous_job_finished(db_session):
    version = create_version(db_session)
    db_session.add(IngestionJob(document_version_id=version.id, status="completed"))
    db_session.flush()

    enqueue_backfill(db_session, target_stage="parsed")

    statuses = sorted(job.status for job in jobs_for(db_session, version))
    assert statuses == ["completed", "pending"]


def test_rejects_unsupported_target(db_session):
    with pytest.raises(ValueError, match="Unsupported target"):
        enqueue_backfill(db_session, target_stage="embedded")


def test_database_rejects_second_active_job(db_session):
    version = create_version(db_session)
    db_session.add(IngestionJob(document_version_id=version.id, status="pending"))
    db_session.flush()

    db_session.add(IngestionJob(document_version_id=version.id, status="retrying"))

    with pytest.raises(IntegrityError, match="uq_ingestion_jobs_one_active"):
        db_session.flush()


def _mark_parsed(version, parser_version="1.0", normalization=None):
    from app.ingestion.normalization import NORMALIZATION_VERSION

    version.processing_status = "parsed"
    version.parsed_artifact_uri = "artifact://sha256/" + "d" * 64
    version.parser_name = "markdown-it"
    version.parser_version = parser_version
    version.normalization_version = normalization or NORMALIZATION_VERSION


def test_stale_backfill_requeues_outdated_parser_version(db_session):
    from app.ingestion.backfill import enqueue_stale_parses
    from app.ingestion.processing import create_parser_registry

    current = create_parser_registry().get_parser("text/markdown").version
    fresh = create_version(db_session)
    _mark_parsed(fresh, parser_version=current)
    stale = create_version(db_session)
    _mark_parsed(stale, parser_version="0.9")
    db_session.flush()

    enqueue_stale_parses(db_session, create_parser_registry())

    assert jobs_for(db_session, fresh) == []
    # A re-parse invalidates the index, so the job targets the full pipeline.
    assert [job.target_stage for job in jobs_for(db_session, stale)] == ["indexed"]


def test_stale_backfill_requeues_outdated_normalization(db_session):
    from app.ingestion.backfill import enqueue_stale_parses
    from app.ingestion.processing import create_parser_registry

    current = create_parser_registry().get_parser("text/markdown").version
    version = create_version(db_session)
    _mark_parsed(version, parser_version=current, normalization="0.1")
    db_session.flush()

    enqueue_stale_parses(db_session, create_parser_registry())
    second = enqueue_stale_parses(db_session, create_parser_registry())

    assert len(jobs_for(db_session, version)) == 1
    assert second["enqueued"] == 0
    assert second["already_active"] == 1


def test_stale_index_backfill_requeues_other_generations(db_session):
    from app.ingestion.backfill import enqueue_stale_index

    current = create_version(db_session, processing_status="indexed")
    current.index_generation = "structure-1.0__model-b"
    old = create_version(db_session, processing_status="indexed")
    old.index_generation = "structure-1.0__model-a"
    parsed_only = create_version(db_session, processing_status="parsed")
    db_session.flush()

    stats = enqueue_stale_index(db_session, "structure-1.0__model-b")

    assert jobs_for(db_session, current) == []
    assert jobs_for(db_session, parsed_only) == []  # normal backfill's job
    assert [job.target_stage for job in jobs_for(db_session, old)] == ["indexed"]
    assert stats["enqueued"] >= 1
