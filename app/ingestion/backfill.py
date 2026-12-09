"""Enqueue jobs for versions that have not reached a target pipeline stage.

Used when the pipeline grows a new stage (e.g. indexing) or a stage must be
rerun (e.g. a new embedding model). The check is on *data state*, not on job
history: a version whose job "completed" at target ``parsed`` is still a
candidate when the target becomes ``indexed``.
"""

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingestion.normalization import NORMALIZATION_VERSION
from app.ingestion.parsers.registry import ParserRegistry, UnsupportedDocumentTypeError
from app.ingestion.pipeline import (
    CURRENT_TARGET_STAGE,
    STAGE_INDEXED,
    STAGE_ORDER,
    SUPPORTED_TARGET_STAGES,
    VERSION_FAILED,
    stage_rank,
)
from app.storage.models import Document, DocumentVersion, IngestionJob

ACTIVE_JOB_PREDICATE = text("status IN ('pending', 'running', 'retrying')")


def enqueue_backfill(
    session: Session,
    target_stage: str,
    include_failed: bool = False,
) -> dict[str, int]:
    """Create one pending job per version below ``target_stage``.

    Safe to run repeatedly and concurrently: the partial unique index
    ``uq_ingestion_jobs_one_active_per_version`` turns a duplicate insert into
    a no-op (``ON CONFLICT DO NOTHING``) instead of a second job.

    A version may finish processing between the eligibility query and the
    insert; the resulting extra job is harmless because the worker reuses the
    stage checkpoint and completes without redoing work.

    Versions marked ``failed`` are skipped by default: their last job failed
    permanently or exhausted its retries, and re-queuing them automatically
    would just repeat the failure. Pass ``include_failed`` after fixing the
    cause (e.g. adding an OCR parser).
    """
    if target_stage not in SUPPORTED_TARGET_STAGES:
        raise ValueError(f"Unsupported target stage: {target_stage}")

    below_target = [s for s in STAGE_ORDER if stage_rank(s) < stage_rank(target_stage)]
    eligible_statuses = list(below_target)
    if include_failed:
        eligible_statuses.append(VERSION_FAILED)

    version_ids = session.scalars(
        select(DocumentVersion.id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.processing_status.in_(eligible_statuses),
            Document.is_deleted.is_(False),
        )
        .order_by(DocumentVersion.created_at, DocumentVersion.id)
    ).all()

    enqueued = _enqueue(session, version_ids, target_stage)

    session.flush()

    return {
        "candidates": len(version_ids),
        "enqueued": enqueued,
        "already_active": len(version_ids) - enqueued,
    }


def enqueue_stale_parses(
    session: Session,
    registry: ParserRegistry,
) -> dict[str, int]:
    """Re-queue parsed versions whose parse checkpoint is out of date.

    A checkpoint is stale when its parser name or version differs from the
    parser now registered for its MIME type, or its normalization version
    differs from the current one. Status alone cannot detect this: the
    version is already "parsed", just with older code.
    """
    rows = session.execute(
        select(
            DocumentVersion.id,
            DocumentVersion.mime_type,
            DocumentVersion.parser_name,
            DocumentVersion.parser_version,
            DocumentVersion.normalization_version,
        )
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.processing_status != VERSION_FAILED,
            DocumentVersion.parsed_artifact_uri.is_not(None),
            Document.is_deleted.is_(False),
        )
        .order_by(DocumentVersion.created_at, DocumentVersion.id)
    ).all()

    stale = []
    for version_id, mime_type, name, version, normalization in rows:
        try:
            parser = registry.get_parser(mime_type)
        except UnsupportedDocumentTypeError:
            continue
        if (name, version, normalization) != (
            parser.name,
            parser.version,
            NORMALIZATION_VERSION,
        ):
            stale.append(version_id)

    # Target the full pipeline: a new parse invalidates the chunks built
    # from the old one, so the version must be re-indexed too.
    enqueued = _enqueue(session, stale, CURRENT_TARGET_STAGE)
    session.flush()

    return {
        "checked": len(rows),
        "stale": len(stale),
        "enqueued": enqueued,
        "already_active": len(stale) - enqueued,
    }


def enqueue_stale_index(session: Session, generation_name: str) -> dict[str, int]:
    """Re-queue indexed versions built by another index generation (a
    different chunker version or embedding model)."""
    version_ids = session.scalars(
        select(DocumentVersion.id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.processing_status == STAGE_INDEXED,
            DocumentVersion.index_generation.is_distinct_from(generation_name),
            Document.is_deleted.is_(False),
        )
        .order_by(DocumentVersion.created_at, DocumentVersion.id)
    ).all()

    enqueued = _enqueue(session, version_ids, STAGE_INDEXED)
    session.flush()

    return {
        "stale": len(version_ids),
        "enqueued": enqueued,
        "already_active": len(version_ids) - enqueued,
    }


def _enqueue(session: Session, version_ids, target_stage: str) -> int:
    """Insert one pending job per version unless one is already active."""
    enqueued = 0
    for version_id in version_ids:
        # RETURNING tells us whether a row was inserted; rowcount is not
        # reliable for ON CONFLICT DO NOTHING across drivers.
        inserted_id = session.execute(
            insert(IngestionJob)
            .values(
                document_version_id=version_id,
                status="pending",
                target_stage=target_stage,
            )
            .on_conflict_do_nothing(
                index_elements=[IngestionJob.document_version_id],
                # Literal SQL, not bound parameters: PostgreSQL can only match
                # a partial index if the predicate is visible at plan time.
                # With parameters, a cached generic plan fails with 42P10.
                index_where=ACTIVE_JOB_PREDICATE,
            )
            .returning(IngestionJob.id)
        ).scalar_one_or_none()

        if inserted_id is not None:
            enqueued += 1
    return enqueued
