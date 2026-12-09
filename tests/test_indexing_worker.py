"""Worker running the full pipeline (parse -> chunk -> embed -> Qdrant)."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.chunking import StructureAwareChunker
from app.embeddings import EmbeddingError
from app.indexing import Indexer, IndexGeneration, QdrantVectorIndex
from app.indexing.activation import reconcile_index
from app.indexing.indexer import VersionMetadata
from app.ingestion.hashing import compute_content_hash
from app.ingestion.worker import IngestionWorker
from app.storage.models import (
    Document,
    DocumentChunk,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)
from app.storage.postgres import database_url
from tests.fakes import FakeEmbedder

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

V1 = """# Leave Policy

## Entitlement

Employees in grades G1 to G4 receive 22 working days of annual leave per year.

## Carry-over

Up to 5 unused days may be carried over to the next year.
"""
V2 = V1.replace("22 working days", "25 working days")


@pytest.fixture
def engine():
    engine = create_engine(database_url.set(database="muqran_test"))
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def indexer(qdrant_client, test_collection_prefix):
    chunker = StructureAwareChunker()
    generation = IndexGeneration.of(
        chunker, "fake-embedder", prefix=test_collection_prefix
    )
    indexer = Indexer(
        chunker=chunker,
        embedder=FakeEmbedder(),
        vector_index=QdrantVectorIndex(qdrant_client, generation.collection),
        generation=generation,
    )
    return indexer


@pytest.fixture
def worker(engine, artifact_store, indexer):
    return IngestionWorker(engine, artifact_store, indexer=indexer, clock=lambda: NOW)


@pytest.fixture
def document_id(engine):
    with Session(engine) as session, session.begin():
        source = KnowledgeSource(
            name=f"Indexing Test {uuid4()}",
            source_type="filesystem",
            base_uri="file:///test/indexing",
        )
        session.add(source)
        session.flush()
        document = Document(
            source_id=source.id,
            external_id="HR-POL-001",
            title="Leave Policy",
            source_uri="file:///test/leave.md",
            department="HR",
            access_groups=["all_employees"],
        )
        session.add(document)
        session.flush()
        ids = (source.id, document.id)

    try:
        yield ids[1]
    finally:
        with Session(engine) as session, session.begin():
            session.execute(
                update(Document)
                .where(Document.id == ids[1])
                .values(active_version_id=None)
            )
            version_ids = select(DocumentVersion.id).where(
                DocumentVersion.document_id == ids[1]
            )
            session.execute(
                delete(IngestionJob).where(
                    IngestionJob.document_version_id.in_(version_ids)
                )
            )
            session.execute(
                delete(DocumentVersion).where(DocumentVersion.document_id == ids[1])
            )
            session.execute(delete(Document).where(Document.id == ids[1]))
            session.execute(delete(KnowledgeSource).where(KnowledgeSource.id == ids[0]))


def add_version(engine, artifact_store, document_id, number, content, effective=None):
    raw = content.encode()
    with Session(engine) as session, session.begin():
        version = DocumentVersion(
            document_id=document_id,
            version_number=number,
            content_hash=compute_content_hash(raw),
            mime_type="text/markdown",
            language="en",
            source_updated_at=NOW - timedelta(days=30),
            effective_from=effective,
            artifact_uri=artifact_store.put(raw),
        )
        session.add(version)
        session.flush()
        session.add(
            IngestionJob(
                document_version_id=version.id, status="pending", target_stage="indexed"
            )
        )
        return version.id


def search(indexer, text, groups=("all_employees",)):
    vector = indexer.embedder.embed_query(text)
    return indexer.vector_index.search(vector, list(groups))


def test_indexed_job_runs_full_pipeline(
    engine, artifact_store, worker, indexer, document_id
):
    version_id = add_version(engine, artifact_store, document_id, 1, V1)

    assert worker.process_next_job() == "completed"

    with Session(engine) as session:
        version = session.get(DocumentVersion, version_id)
        document = session.get(Document, document_id)
        chunks = session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_version_id == version_id)
        ).all()

        assert version.processing_status == "indexed"
        assert version.parser_name is not None
        assert version.index_generation == indexer.generation.name
        assert version.chunk_count == len(chunks) > 0
        assert document.active_version_id == version_id

    hits = search(indexer, "annual leave days")
    assert hits and hits[0].payload["external_id"] == "HR-POL-001"
    assert {h.id for h in hits} == {str(c.id) for c in chunks}


def test_new_version_replaces_old_in_search(
    engine, artifact_store, worker, indexer, document_id
):
    add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    v2 = add_version(engine, artifact_store, document_id, 2, V2)
    worker.process_next_job()

    hits = search(indexer, "annual leave days")

    assert {h.payload["version_id"] for h in hits} == {str(v2)}
    assert any("25 working days" in h.payload["text"] for h in hits)


def test_future_effective_version_waits_for_its_date(
    engine, artifact_store, worker, indexer, document_id
):
    v1 = add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    v2 = add_version(
        engine, artifact_store, document_id, 2, V2, effective=NOW + timedelta(days=5)
    )
    worker.process_next_job()

    with Session(engine) as session:
        assert session.get(DocumentVersion, v2).processing_status == "indexed"
        assert session.get(Document, document_id).active_version_id == v1
    assert {h.payload["version_id"] for h in search(indexer, "leave")} == {str(v1)}

    # The effective date arrives: the periodic reconcile switches versions.
    with Session(engine) as session, session.begin():
        reconcile_index(session, indexer.vector_index, NOW + timedelta(days=6))

    with Session(engine) as session:
        assert session.get(Document, document_id).active_version_id == v2
    assert {h.payload["version_id"] for h in search(indexer, "leave")} == {str(v2)}


def test_restricted_document_is_not_returned_to_other_groups(
    engine, artifact_store, worker, indexer, document_id
):
    with Session(engine) as session, session.begin():
        session.get(Document, document_id).access_groups = ["hr_managers"]
    add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()

    assert search(indexer, "annual leave") == []
    assert search(indexer, "annual leave", groups=["all_employees", "hr_managers"])


def test_embedding_outage_is_retried(
    engine, artifact_store, worker, indexer, document_id
):
    version_id = add_version(engine, artifact_store, document_id, 1, V1)

    def unavailable(texts):
        raise EmbeddingError("connection refused")

    indexer.embedder.embed_documents = unavailable

    assert worker.process_next_job() == "retrying"
    with Session(engine) as session:
        # Parsing happened but did not commit: the job is retried as a whole.
        assert session.get(DocumentVersion, version_id).processing_status == "pending"


def test_rerun_reuses_index_checkpoint(
    engine, artifact_store, worker, indexer, document_id
):
    version_id = add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    calls = indexer.embedder.calls

    with Session(engine) as session, session.begin():
        session.add(
            IngestionJob(
                document_version_id=version_id, status="pending", target_stage="indexed"
            )
        )

    assert worker.process_next_job() == "completed"
    assert indexer.embedder.calls == calls


def test_failed_activation_sync_is_repaired_by_reconcile(
    engine, artifact_store, worker, indexer, document_id, monkeypatch
):
    add_version(engine, artifact_store, document_id, 1, V1)

    def broken(*args, **kwargs):
        raise ConnectionError("qdrant unavailable")

    monkeypatch.setattr(indexer.vector_index, "sync_document", broken)
    assert worker.process_next_job() == "completed"
    monkeypatch.undo()

    assert search(indexer, "annual leave") == []  # fails closed, not open

    with Session(engine) as session, session.begin():
        reconcile_index(session, indexer.vector_index, NOW)

    assert search(indexer, "annual leave")


def test_worker_without_indexer_rejects_indexed_jobs(
    engine, artifact_store, document_id
):
    add_version(engine, artifact_store, document_id, 1, V1)
    worker = IngestionWorker(engine, artifact_store)

    assert worker.process_next_job() == "failed"


def guarded(engine, indexer):
    from app.retrieval import DenseRetriever, PostgresAccessGuard

    return DenseRetriever(
        indexer.embedder, indexer.vector_index, PostgresAccessGuard(engine)
    )


def test_guard_enforces_revocation_before_index_sync(
    engine, artifact_store, worker, indexer, document_id
):
    add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    retriever = guarded(engine, indexer)
    assert retriever.retrieve("annual leave", ["all_employees"])

    # ACL revoked in PostgreSQL; Qdrant still has the old copy.
    with Session(engine) as session, session.begin():
        session.get(Document, document_id).access_groups = ["hr_managers"]

    assert search(indexer, "annual leave")  # stale copy would still serve it
    assert retriever.retrieve("annual leave", ["all_employees"]) == []

    # Revocation is immediate; a new grant appears once the copy is synced
    # (both directions fail closed).
    assert retriever.retrieve("annual leave", ["hr_managers"]) == []
    with Session(engine) as session, session.begin():
        reconcile_index(session, indexer.vector_index, NOW)
    assert retriever.retrieve("annual leave", ["hr_managers"])


def test_guard_drops_deleted_documents_and_inactive_versions(
    engine, artifact_store, worker, indexer, document_id
):
    v1 = add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    retriever = guarded(engine, indexer)

    with Session(engine) as session, session.begin():
        session.get(Document, document_id).active_version_id = None
    assert retriever.retrieve("annual leave", ["all_employees"]) == []

    with Session(engine) as session, session.begin():
        document = session.get(Document, document_id)
        document.active_version_id = v1
        document.is_deleted = True
    assert retriever.retrieve("annual leave", ["all_employees"]) == []


def test_reconcile_deletes_points_of_hard_deleted_documents(
    engine, artifact_store, worker, indexer, document_id
):
    add_version(engine, artifact_store, document_id, 1, V1)
    worker.process_next_job()
    ghost = VersionMetadata(
        document_id=uuid4(),
        version_id=uuid4(),
        version_number=1,
        external_id="GHOST-1",
        title="Deleted document",
        department="HR",
        language="en",
        document_type="policy",
        access_groups=["all_employees"],
        effective_from=None,
        is_active=True,
    )
    indexer.index_version(ghost, worker.process_content(V1.encode(), "text/markdown"))

    with Session(engine) as session, session.begin():
        stats = reconcile_index(session, indexer.vector_index, NOW)

    assert stats["orphans_deleted"] == 1
    assert indexer.vector_index.document_ids() == {str(document_id)}


def test_lost_ownership_reprojects_committed_state(
    engine, artifact_store, worker, indexer, document_id
):
    add_version(engine, artifact_store, document_id, 1, V1)
    real_index_version = indexer.index_version

    def index_then_lose_ownership(metadata, parsed):
        result = real_index_version(
            replace(metadata, is_active=True), parsed
        )  # stale snapshot claims "active"
        with Session(engine) as session, session.begin():
            job = session.scalar(
                select(IngestionJob).where(IngestionJob.status == "running")
            )
            job.attempt_count += 1  # another worker recovered the job
        return result

    indexer.index_version = index_then_lose_ownership

    assert worker.process_next_job() == "ownership_lost"
    # Nothing committed, so no version is active: the stale "active" points
    # written by the lost attempt must be hidden again.
    assert search(indexer, "annual leave") == []
