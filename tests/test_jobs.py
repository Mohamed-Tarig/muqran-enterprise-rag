from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.ingestion.jobs import (
    claim_next_job,
    complete_job,
    fail_job,
    get_owned_running_job,
    recover_stale_jobs,
)
from app.storage.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)
from app.storage.postgres import database_url


def create_job(
    session,
    status="pending",
    attempt_count=0,
    max_attempts=3,
):
    source = KnowledgeSource(
        name="Job Test Source",
        source_type="filesystem",
        base_uri="file:///test/jobs",
    )

    session.add(source)
    session.flush()

    document = Document(
        source_id=source.id,
        external_id="JOB-001",
        title="Job Test Document",
        source_uri="file:///test/jobs/doc.md",
        department="IT",
    )

    session.add(document)
    session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        content_hash="a" * 64,
        mime_type="text/markdown",
        language="en",
        source_updated_at=datetime.now(UTC),
    )

    session.add(version)
    session.flush()

    job = IngestionJob(
        document_version_id=version.id,
        status=status,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
    )

    session.add(job)
    session.flush()

    return job


def test_claim_pending_job(db_session):
    job = create_job(db_session)

    claimed = claim_next_job(db_session)

    assert claimed.id == job.id
    assert claimed.status == "running"
    assert claimed.attempt_count == 1
    assert claimed.started_at is not None


def test_claim_retrying_job(db_session):
    job = create_job(
        db_session,
        status="retrying",
        attempt_count=1,
    )

    claimed = claim_next_job(db_session)

    assert claimed.id == job.id
    assert claimed.status == "running"
    assert claimed.attempt_count == 2


def test_running_job_not_claimed_again(db_session):
    create_job(
        db_session,
        status="running",
        attempt_count=1,
    )

    assert claim_next_job(db_session) is None


def test_exhausted_job_not_claimed(db_session):
    create_job(
        db_session,
        status="retrying",
        attempt_count=3,
        max_attempts=3,
    )

    assert claim_next_job(db_session) is None


def test_locked_job_skipped_by_second_worker():
    test_engine = create_engine(database_url.set(database="muqran_test"))

    job_id = None

    try:
        with Session(test_engine) as setup, setup.begin():
            job = create_job(setup)
            job_id = job.id

        with (
            Session(test_engine) as worker_a,
            Session(test_engine) as worker_b,
        ):
            claimed_a = claim_next_job(worker_a)

            assert claimed_a.id == job_id

            claimed_b = claim_next_job(worker_b)

            assert claimed_b is None

            worker_a.rollback()
            worker_b.rollback()

    finally:
        try:
            if job_id is not None:
                with Session(test_engine) as cleanup, cleanup.begin():
                    job = cleanup.get(IngestionJob, job_id)

                    version = cleanup.get(
                        DocumentVersion,
                        job.document_version_id,
                    )

                    document = cleanup.get(
                        Document,
                        version.document_id,
                    )

                    source = cleanup.get(
                        KnowledgeSource,
                        document.source_id,
                    )

                    for record in [job, version, document, source]:
                        cleanup.delete(record)
                        cleanup.flush()
        finally:
            test_engine.dispose()


def test_complete_running_job(db_session):
    job = create_job(db_session)

    claim_next_job(db_session)
    complete_job(db_session, job)

    assert job.status == "completed"
    assert job.completed_at is not None
    assert job.error_message is None
    assert job.attempt_count == 1


def test_failed_attempt_schedules_retry(db_session):
    job = create_job(db_session)

    claim_next_job(db_session)

    result = fail_job(db_session, job, "Temporary processing error")

    assert result == "retrying"
    assert job.status == "retrying"
    assert job.attempt_count == 1
    assert job.completed_at is None
    assert job.error_message == "Temporary processing error"


def test_exhausted_attempts_mark_job_failed(db_session):
    job = create_job(
        db_session,
        attempt_count=2,
        max_attempts=3,
    )

    claim_next_job(db_session)

    result = fail_job(db_session, job, "Processing failed")

    assert result == "failed"
    assert job.status == "failed"
    assert job.attempt_count == 3
    assert job.completed_at is not None
    assert claim_next_job(db_session) is None


def test_retry_then_success(db_session):
    job = create_job(db_session)

    claim_next_job(db_session)
    fail_job(db_session, job, "Temporary error")

    claimed = claim_next_job(db_session)

    assert claimed.id == job.id
    assert claimed.attempt_count == 2
    assert claimed.error_message is None

    complete_job(db_session, claimed)

    assert job.status == "completed"
    assert job.attempt_count == 2


def test_cannot_complete_pending_job(db_session):
    job = create_job(db_session)

    with pytest.raises(ValueError, match="Only running"):
        complete_job(db_session, job)

    assert job.status == "pending"


def test_cannot_fail_pending_job(db_session):
    job = create_job(db_session)

    with pytest.raises(ValueError, match="Only running"):
        fail_job(db_session, job, "Invalid transition")

    assert job.status == "pending"


def test_completed_job_not_claimed_again(db_session):
    job = create_job(db_session)

    claim_next_job(db_session)
    complete_job(db_session, job)

    assert claim_next_job(db_session) is None


def test_recover_stale_job(db_session):
    job = create_job(db_session)
    claim_next_job(db_session)

    job.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.flush()

    stats = recover_stale_jobs(db_session, timeout_seconds=300)

    assert stats == {
        "recovered": 1,
        "retrying": 1,
        "failed": 0,
    }

    assert job.status == "retrying"
    assert job.attempt_count == 1


def test_stale_job_with_exhausted_attempts_fails(db_session):
    job = create_job(db_session, attempt_count=2)
    claim_next_job(db_session)

    job.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.flush()

    stats = recover_stale_jobs(db_session, timeout_seconds=300)

    assert stats["failed"] == 1
    assert job.status == "failed"
    assert job.completed_at is not None


def test_fresh_running_job_not_recovered(db_session):
    job = create_job(db_session)
    claim_next_job(db_session)

    stats = recover_stale_jobs(db_session, timeout_seconds=300)

    assert stats["recovered"] == 0
    assert job.status == "running"


def test_current_attempt_retains_ownership(db_session):
    job = create_job(db_session)
    claim_next_job(db_session)

    owned_job = get_owned_running_job(db_session, job.id, job.attempt_count)

    assert owned_job is not None
    assert owned_job.id == job.id


def test_old_attempt_loses_ownership(db_session):
    job = create_job(db_session)
    claim_next_job(db_session)

    old_attempt = job.attempt_count

    job.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.flush()

    recover_stale_jobs(db_session)
    claim_next_job(db_session)

    assert job.attempt_count == old_attempt + 1

    assert get_owned_running_job(db_session, job.id, old_attempt) is None

    assert get_owned_running_job(db_session, job.id, job.attempt_count) is not None


def test_recovered_job_cannot_be_completed_by_old_owner(db_session):
    job = create_job(db_session)
    claim_next_job(db_session)

    old_attempt = job.attempt_count

    job.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.flush()

    recover_stale_jobs(db_session)

    assert job.status == "retrying"

    assert get_owned_running_job(db_session, job.id, old_attempt) is None
