"""Enqueue jobs for versions that have not reached a target pipeline stage.

Used when the pipeline grows a new stage (e.g. indexing) or a stage must be
rerun (e.g. a new embedding model). The check is on *data state*, not on job
history: a version whose job "completed" at target ``parsed`` is still a
candidate when the target becomes ``indexed``.
"""

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingestion.pipeline import (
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

    session.flush()

    return {
        "candidates": len(version_ids),
        "enqueued": enqueued,
        "already_active": len(version_ids) - enqueued,
    }
