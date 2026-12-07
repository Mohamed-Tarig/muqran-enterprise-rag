from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.ingestion.hashing import compute_content_hash
from app.ingestion.jobs import claim_next_job
from app.ingestion.worker import IngestionWorker
from app.storage.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)
from app.storage.postgres import database_url


@pytest.fixture
def worker_engine():
    engine = create_engine(database_url.set(database="muqran_test"))

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def worker_job(worker_engine, artifact_store):
    content = b"Muqran enterprise knowledge document"
    artifact_uri = artifact_store.put(content)

    with Session(worker_engine) as session, session.begin():
        source = KnowledgeSource(
            name=f"Worker Test {uuid4()}",
            source_type="filesystem",
            base_uri="file:///test/worker",
        )

        session.add(source)
        session.flush()

        document = Document(
            source_id=source.id,
            external_id="WORKER-001",
            title="Worker Test Document",
            source_uri="file:///test/doc.md",
            department="IT",
        )

        session.add(document)
        session.flush()

        version = DocumentVersion(
            document_id=document.id,
            version_number=1,
            content_hash=compute_content_hash(content),
            mime_type="text/markdown",
            language="en",
            source_updated_at=datetime.now(UTC),
            artifact_uri=artifact_uri,
        )

        session.add(version)
        session.flush()

        job = IngestionJob(
            document_version_id=version.id,
            status="pending",
        )

        session.add(job)
        session.flush()

        ids = {
            "source": source.id,
            "document": document.id,
            "version": version.id,
            "job": job.id,
            "artifact_uri": artifact_uri,
        }

    try:
        yield ids
    finally:
        with Session(worker_engine) as session, session.begin():
            for model, key in [
                (IngestionJob, "job"),
                (DocumentVersion, "version"),
                (Document, "document"),
                (KnowledgeSource, "source"),
            ]:
                record = session.get(model, ids[key])

                if record is not None:
                    session.delete(record)
                    session.flush()


def test_worker_empty_queue(worker_engine, artifact_store):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() is None


def test_worker_completes_valid_job(worker_engine, artifact_store, worker_job):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.status == "completed"
        assert job.attempt_count == 1
        assert job.completed_at is not None
        assert job.error_message is None


def test_worker_does_not_reprocess_completed_job(
    worker_engine, artifact_store, worker_job
):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "completed"
    assert worker.process_next_job() is None


def test_worker_retries_missing_artifact(worker_engine, artifact_store, worker_job):
    content_hash = worker_job["artifact_uri"].rsplit("/", 1)[-1]

    path = artifact_store.root_path / content_hash[:2] / content_hash
    path.unlink()

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "retrying"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.attempt_count == 1
        assert job.error_message is not None


def test_worker_rejects_hash_mismatch(worker_engine, artifact_store, worker_job):
    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])

        version.content_hash = "b" * 64

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "retrying"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert "hash mismatch" in job.error_message


def test_worker_exhausts_retry_limit(worker_engine, artifact_store, worker_job):
    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])

        version.artifact_uri = None

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "retrying"
    assert worker.process_next_job() == "retrying"
    assert worker.process_next_job() == "failed"
    assert worker.process_next_job() is None

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.status == "failed"
        assert job.attempt_count == 3
        assert job.completed_at is not None


def test_worker_does_not_mark_version_indexed(
    worker_engine, artifact_store, worker_job
):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        version = session.get(DocumentVersion, worker_job["version"])

        document = session.scalar(
            select(Document).where(Document.id == worker_job["document"])
        )

        assert version.processing_status == "pending"
        assert version.indexed_at is None
        assert document.active_version_id is None


def test_worker_recovers_and_processes_stale_job(
    worker_engine, artifact_store, worker_job
):
    with Session(worker_engine) as session, session.begin():
        job = claim_next_job(session)

        job.started_at = datetime.now(UTC) - timedelta(minutes=10)

    worker = IngestionWorker(worker_engine, artifact_store)

    stats = worker.recover_stale_jobs()

    assert stats["recovered"] == 1
    assert stats["retrying"] == 1
    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.status == "completed"
        assert job.attempt_count == 2


@pytest.mark.parametrize("processing_fails", [False, True])
def test_worker_rejects_stale_attempt_finalization(
    worker_engine,
    artifact_store,
    worker_job,
    monkeypatch,
    processing_fails,
):
    worker = IngestionWorker(worker_engine, artifact_store)

    def simulate_recovery(content, mime_type, language=None):
        with Session(worker_engine) as session, session.begin():
            job = session.get(IngestionJob, worker_job["job"])

            job.started_at = datetime.now(UTC) - timedelta(minutes=10)

        worker.recover_stale_jobs()

        with Session(worker_engine) as session, session.begin():
            claimed = claim_next_job(session)
            assert claimed.attempt_count == 2

        if processing_fails:
            return worker.processor.process(
                content,
                mime_type,
                language,
            )
            raise RuntimeError("Old worker processing failed")

    monkeypatch.setattr(worker, "process_content", simulate_recovery)

    assert worker.process_next_job() == "ownership_lost"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.status == "running"
        assert job.attempt_count == 2
        assert job.completed_at is None
        assert job.error_message is None
