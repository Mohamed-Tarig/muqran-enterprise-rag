from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.pipeline import STAGE_PENDING, VERSION_FAILED
from app.storage.models import DocumentVersion, IngestionJob


def claim_next_job(session: Session) -> IngestionJob | None:
    job = session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.status.in_(["pending", "retrying"]),
            IngestionJob.attempt_count < IngestionJob.max_attempts,
        )
        .order_by(
            IngestionJob.created_at,
            IngestionJob.id,
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )

    if job is None:
        return None

    job.status = "running"
    job.attempt_count += 1
    job.started_at = datetime.now(UTC)
    job.completed_at = None
    job.error_message = None

    session.flush()

    return job


def complete_job(
    session: Session,
    job: IngestionJob,
) -> None:
    if job.status != "running":
        raise ValueError("Only running jobs can be completed")

    job.status = "completed"
    job.completed_at = datetime.now(UTC)
    job.error_message = None

    session.flush()


def fail_job(
    session: Session,
    job: IngestionJob,
    error_message: str,
    permanent: bool = False,
) -> str:
    """Record a failed attempt.

    Transient failures go to ``retrying`` until ``max_attempts`` is reached.
    Permanent failures (see ``PermanentProcessingError``) fail immediately,
    because retrying the same input with the same pipeline cannot succeed.
    """
    if job.status != "running":
        raise ValueError("Only running jobs can be failed")

    job.error_message = error_message

    if permanent or job.attempt_count >= job.max_attempts:
        job.status = "failed"
        job.completed_at = datetime.now(UTC)
        _mark_unprocessed_version_failed(session, job)
    else:
        job.status = "retrying"
        job.completed_at = None

    session.flush()

    return job.status


def recover_stale_jobs(
    session: Session,
    timeout_seconds: int = 300,
) -> dict[str, int]:
    if timeout_seconds <= 0:
        raise ValueError("Timeout must be positive")

    cutoff = datetime.now(UTC) - timedelta(seconds=timeout_seconds)

    jobs = session.scalars(
        select(IngestionJob)
        .where(
            IngestionJob.status == "running",
            IngestionJob.started_at <= cutoff,
        )
        .with_for_update(skip_locked=True)
    ).all()

    stats = {
        "recovered": 0,
        "retrying": 0,
        "failed": 0,
    }

    for job in jobs:
        result = fail_job(
            session,
            job,
            error_message="Job processing timeout exceeded",
        )

        stats["recovered"] += 1
        stats[result] += 1

    return stats


def get_owned_running_job(
    session: Session,
    job_id,
    attempt_count: int,
) -> IngestionJob | None:
    return session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.id == job_id,
            IngestionJob.status == "running",
            IngestionJob.attempt_count == attempt_count,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _mark_unprocessed_version_failed(session: Session, job: IngestionJob) -> None:
    """Flag a version that never reached any stage as failed.

    A version that already reached a stage (e.g. ``parsed``) keeps it: a failed
    re-run must not hide usable progress. The failure itself is on the job.
    """
    version = session.get(DocumentVersion, job.document_version_id)

    if version is not None and version.processing_status == STAGE_PENDING:
        version.processing_status = VERSION_FAILED
        session.flush()
