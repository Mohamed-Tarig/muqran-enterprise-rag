from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.ingestion.worker as worker_module
from app.ingestion.hashing import compute_content_hash
from app.ingestion.jobs import claim_next_job
from app.ingestion.normalization import NORMALIZATION_VERSION
from app.ingestion.parsed_artifacts import load_parsed_document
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


def test_worker_fails_hash_mismatch_permanently(
    worker_engine, artifact_store, worker_job
):
    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])

        version.content_hash = "b" * 64

    worker = IngestionWorker(worker_engine, artifact_store)

    # A corrupted snapshot cannot be fixed by retrying: fail on attempt 1.
    assert worker.process_next_job() == "failed"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])
        version = session.get(DocumentVersion, worker_job["version"])

        assert job.attempt_count == 1
        assert "hash mismatch" in job.error_message
        assert version.processing_status == "failed"


def test_worker_fails_missing_artifact_uri_permanently(
    worker_engine, artifact_store, worker_job
):
    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])

        version.artifact_uri = None

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "failed"
    assert worker.process_next_job() is None


def test_worker_exhausts_retry_limit(worker_engine, artifact_store, worker_job):
    # A missing raw file is treated as transient (storage may be unmounted),
    # so it is retried until max_attempts is reached.
    content_hash = worker_job["artifact_uri"].rsplit("/", 1)[-1]
    (artifact_store.root_path / content_hash[:2] / content_hash).unlink()

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "retrying"
    assert worker.process_next_job() == "retrying"
    assert worker.process_next_job() == "failed"
    assert worker.process_next_job() is None

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])
        version = session.get(DocumentVersion, worker_job["version"])

        assert job.status == "failed"
        assert job.attempt_count == 3
        assert job.completed_at is not None
        assert version.processing_status == "failed"


def test_worker_marks_version_parsed_not_indexed(
    worker_engine, artifact_store, worker_job
):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        version = session.get(DocumentVersion, worker_job["version"])
        document = session.get(Document, worker_job["document"])

        assert version.processing_status == "parsed"
        assert version.parsed_artifact_uri is not None
        assert version.indexed_at is None
        # Not searchable yet, so it must not become the active version.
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
            raise RuntimeError("Old worker processing failed")

        return worker.processor.process(
            content,
            mime_type,
            language,
        )

    monkeypatch.setattr(worker, "process_content", simulate_recovery)

    assert worker.process_next_job() == "ownership_lost"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.status == "running"
        assert job.attempt_count == 2
        assert job.completed_at is None
        assert job.error_message is None

        # The stale attempt must not have written its result to the version.
        version = session.get(DocumentVersion, worker_job["version"])

        assert version.processing_status == "pending"
        assert version.parsed_artifact_uri is None
        assert version.parsed_at is None


# --- Staged pipeline: checkpoints, atomicity, permanent failures ----------


def _requeue(engine, version_id, target_stage="parsed", reset_status=True):
    """Create a fresh pending job for an already processed version."""
    with Session(engine) as session, session.begin():
        if reset_status:
            version = session.get(DocumentVersion, version_id)
            version.processing_status = "pending"

        job = IngestionJob(
            document_version_id=version_id,
            status="pending",
            target_stage=target_stage,
        )
        session.add(job)
        session.flush()

        return job.id


def _delete_job(engine, job_id):
    with Session(engine) as session, session.begin():
        job = session.get(IngestionJob, job_id)
        if job is not None:
            session.delete(job)


def test_worker_persists_loadable_parsed_artifact(
    worker_engine, artifact_store, worker_job
):
    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        version = session.get(DocumentVersion, worker_job["version"])

        assert version.parser_name == "markdown-it"
        assert version.parser_version == "1.0"
        assert version.normalization_version == NORMALIZATION_VERSION
        assert version.parsed_at is not None

        parsed = load_parsed_document(version.parsed_artifact_uri, artifact_store)

    assert parsed.blocks[0].text == "Muqran enterprise knowledge document"


def test_worker_reuses_valid_parse_checkpoint(
    worker_engine, artifact_store, worker_job, monkeypatch
):
    worker = IngestionWorker(worker_engine, artifact_store)
    assert worker.process_next_job() == "completed"

    job_id = _requeue(worker_engine, worker_job["version"])

    def must_not_parse(*args, **kwargs):
        raise AssertionError("valid checkpoint should be reused")

    monkeypatch.setattr(worker, "process_content", must_not_parse)

    try:
        assert worker.process_next_job() == "completed"

        with Session(worker_engine) as session:
            version = session.get(DocumentVersion, worker_job["version"])
            assert version.processing_status == "parsed"
    finally:
        _delete_job(worker_engine, job_id)


def test_worker_reparses_when_parser_version_changes(
    worker_engine, artifact_store, worker_job, monkeypatch
):
    worker = IngestionWorker(worker_engine, artifact_store)
    assert worker.process_next_job() == "completed"

    job_id = _requeue(worker_engine, worker_job["version"])

    parser = worker.processor.registry.get_parser("text/markdown")
    monkeypatch.setattr(parser, "version", "2.0")

    try:
        assert worker.process_next_job() == "completed"

        with Session(worker_engine) as session:
            version = session.get(DocumentVersion, worker_job["version"])
            assert version.parser_version == "2.0"
    finally:
        _delete_job(worker_engine, job_id)


def test_finalization_is_atomic(worker_engine, artifact_store, worker_job, monkeypatch):
    # If completing the job fails, the parse checkpoint written in the same
    # transaction must roll back too: no "parsed" version with a running job.
    def broken_complete(session, job):
        raise RuntimeError("simulated crash during finalization")

    monkeypatch.setattr(worker_module, "complete_job", broken_complete)

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "retrying"

    with Session(worker_engine) as session:
        version = session.get(DocumentVersion, worker_job["version"])

        assert version.processing_status == "pending"
        assert version.parsed_artifact_uri is None
        assert version.parsed_at is None


def test_worker_fails_unsupported_mime_type_permanently(
    worker_engine, artifact_store, worker_job
):
    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])
        version.mime_type = "application/x-unknown"

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "failed"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.attempt_count == 1
        assert "No parser registered" in job.error_message


def test_failed_rerun_keeps_reached_stage(worker_engine, artifact_store, worker_job):
    worker = IngestionWorker(worker_engine, artifact_store)
    assert worker.process_next_job() == "completed"

    # A job targeting a stage this worker cannot run fails permanently, but
    # the version keeps the "parsed" progress it already has.
    job_id = _requeue(
        worker_engine,
        worker_job["version"],
        target_stage="indexed",
        reset_status=False,
    )

    try:
        assert worker.process_next_job() == "failed"

        with Session(worker_engine) as session:
            version = session.get(DocumentVersion, worker_job["version"])
            job = session.get(IngestionJob, job_id)

            assert version.processing_status == "parsed"
            assert "not supported" in job.error_message
    finally:
        _delete_job(worker_engine, job_id)


def test_worker_repairs_corrupted_parse_checkpoint(
    worker_engine, artifact_store, worker_job
):
    worker = IngestionWorker(worker_engine, artifact_store)
    assert worker.process_next_job() == "completed"

    with Session(worker_engine) as session:
        parsed_uri = session.get(
            DocumentVersion, worker_job["version"]
        ).parsed_artifact_uri

    artifact_store._get_path(parsed_uri).write_bytes(b"corrupted")
    job_id = _requeue(worker_engine, worker_job["version"])

    try:
        # Checkpoint is invalid, so the worker re-parses; the identical output
        # hashes to the same path and the store repairs the corrupted file.
        assert worker.process_next_job() == "completed"
        assert load_parsed_document(parsed_uri, artifact_store).blocks
    finally:
        _delete_job(worker_engine, job_id)


def test_worker_fails_malformed_docx_permanently(
    worker_engine, artifact_store, worker_job
):
    content = b"PK\x03\x04 truncated zip"
    artifact_uri = artifact_store.put(content)

    with Session(worker_engine) as session, session.begin():
        version = session.get(DocumentVersion, worker_job["version"])
        version.mime_type = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        version.artifact_uri = artifact_uri
        version.content_hash = compute_content_hash(content)

    worker = IngestionWorker(worker_engine, artifact_store)

    assert worker.process_next_job() == "failed"

    with Session(worker_engine) as session:
        job = session.get(IngestionJob, worker_job["job"])

        assert job.attempt_count == 1
        assert "Parsing failed" in job.error_message
