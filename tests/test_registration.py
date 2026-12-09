from datetime import UTC, datetime

from sqlalchemy import func, select

from app.ingestion.connectors.base import SourceDocument
from app.ingestion.registration import register_document
from app.storage.models import Document, DocumentVersion, IngestionJob, KnowledgeSource


def create_source(session, name="Corporate"):
    source = KnowledgeSource(
        name=name, source_type="filesystem", base_uri=f"file:///sources/{name.lower()}"
    )
    session.add(source)
    session.flush()
    return source


def create_metadata():
    return SourceDocument(
        external_id="HR-001",
        title="Annual Leave Policy",
        source_uri="file:///sources/corporate/leave.md",
        department="HR",
        language="en",
        access_group="all_employees",
        mime_type="text/markdown",
        source_updated_at=datetime.now(UTC),
    )


def count_records(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_register_new_document(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    result = register_document(
        db_session,
        source,
        metadata,
        b"Annual leave: 21 days",
        artifact_store=artifact_store,
    )
    assert result == "created"
    assert count_records(db_session, Document) == 1
    assert count_records(db_session, DocumentVersion) == 1
    assert count_records(db_session, IngestionJob) == 1
    version = db_session.scalar(select(DocumentVersion))
    job = db_session.scalar(select(IngestionJob))
    assert version.version_number == 1
    assert version.processing_status == "pending"
    assert job.status == "pending"
    assert job.document_version_id == version.id


def test_identical_content_is_idempotent(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    content = b"Annual leave: 21 days"
    register_document(
        db_session, source, metadata, content, artifact_store=artifact_store
    )
    result = register_document(
        db_session, source, metadata, content, artifact_store=artifact_store
    )
    assert result == "unchanged"
    assert count_records(db_session, Document) == 1
    assert count_records(db_session, DocumentVersion) == 1
    assert count_records(db_session, IngestionJob) == 1


def test_changed_content_creates_new_version(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    register_document(
        db_session,
        source,
        metadata,
        b"Annual leave: 21 days",
        artifact_store=artifact_store,
    )
    result = register_document(
        db_session,
        source,
        metadata,
        b"Annual leave: 30 days",
        artifact_store=artifact_store,
    )
    assert result == "updated"
    assert count_records(db_session, Document) == 1
    assert count_records(db_session, DocumentVersion) == 2
    assert count_records(db_session, IngestionJob) == 2
    versions = db_session.scalars(
        select(DocumentVersion).order_by(DocumentVersion.version_number)
    ).all()
    assert versions[0].version_number == 1
    assert versions[1].version_number == 2
    assert versions[0].content_hash != versions[1].content_hash


def test_metadata_update_without_new_version(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    content = b"Annual leave: 21 days"
    register_document(
        db_session, source, metadata, content, artifact_store=artifact_store
    )
    updated_metadata = metadata.model_copy(
        update={"title": "Employee Annual Leave Policy"}
    )
    result = register_document(
        db_session, source, updated_metadata, content, artifact_store=artifact_store
    )
    document = db_session.scalar(select(Document))
    assert result == "unchanged"
    assert document.title == "Employee Annual Leave Policy"
    assert count_records(db_session, DocumentVersion) == 1
    assert count_records(db_session, IngestionJob) == 1


def test_new_version_does_not_replace_active_version(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    register_document(
        db_session,
        source,
        metadata,
        b"Annual leave: 21 days",
        artifact_store=artifact_store,
    )
    document = db_session.scalar(select(Document))
    version = db_session.scalar(select(DocumentVersion))
    version.processing_status = "indexed"
    document.active_version_id = version.id
    db_session.flush()
    register_document(
        db_session,
        source,
        metadata,
        b"Annual leave: 30 days",
        artifact_store=artifact_store,
    )
    assert document.active_version_id == version.id
    latest = db_session.scalar(
        select(DocumentVersion).order_by(DocumentVersion.version_number.desc()).limit(1)
    )
    assert latest.version_number == 2
    assert latest.processing_status == "pending"
    assert latest.id != document.active_version_id


def test_document_identity_is_source_scoped(db_session, artifact_store):
    source_a = create_source(db_session, "Corporate")
    source_b = create_source(db_session, "IT")
    metadata = create_metadata()
    result_a = register_document(
        db_session, source_a, metadata, b"Content A", artifact_store=artifact_store
    )
    result_b = register_document(
        db_session, source_b, metadata, b"Content B", artifact_store=artifact_store
    )
    assert result_a == "created"
    assert result_b == "created"
    assert count_records(db_session, Document) == 2
    assert count_records(db_session, DocumentVersion) == 2
    assert count_records(db_session, IngestionJob) == 2


def test_registration_persists_raw_artifact(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    content = b"Original enterprise document"

    register_document(
        db_session,
        source,
        metadata,
        content,
        artifact_store,
    )

    version = db_session.scalar(select(DocumentVersion))

    assert version.artifact_uri is not None
    assert artifact_store.exists(version.artifact_uri)
    assert artifact_store.get(version.artifact_uri) == content

    assert version.artifact_uri.endswith(version.content_hash)


def test_updated_document_preserves_original_artifact(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()

    original = b"Annual leave: 21 days"
    updated = b"Annual leave: 30 days"

    register_document(
        db_session,
        source,
        metadata,
        original,
        artifact_store,
    )

    register_document(
        db_session,
        source,
        metadata,
        updated,
        artifact_store,
    )

    versions = db_session.scalars(
        select(DocumentVersion).order_by(DocumentVersion.version_number)
    ).all()

    assert len(versions) == 2

    assert versions[0].artifact_uri != versions[1].artifact_uri
    assert artifact_store.get(versions[0].artifact_uri) == original
    assert artifact_store.get(versions[1].artifact_uri) == updated


def test_repeated_registration_deduplicates_artifacts(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata()
    content = b"Unchanged enterprise document"

    for _ in range(3):
        register_document(
            db_session,
            source,
            metadata,
            content,
            artifact_store,
        )

    assert count_records(db_session, DocumentVersion) == 1
    assert count_records(db_session, IngestionJob) == 1

    files = [p for p in artifact_store.root_path.rglob("*") if p.is_file()]

    assert len(files) == 1


def test_new_document_stores_access_group(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata().model_copy(update={"access_group": "hr_managers"})

    register_document(db_session, source, metadata, b"x", artifact_store=artifact_store)

    assert db_session.scalar(select(Document)).access_groups == ["hr_managers"]


def test_access_group_change_is_persisted_without_new_version(
    db_session, artifact_store
):
    source = create_source(db_session)
    metadata = create_metadata()
    register_document(db_session, source, metadata, b"x", artifact_store=artifact_store)

    revoked = metadata.model_copy(update={"access_group": "executives"})
    result = register_document(
        db_session, source, revoked, b"x", artifact_store=artifact_store
    )

    assert result == "unchanged"
    assert db_session.scalar(select(Document)).access_groups == ["executives"]


def test_effective_date_correction_updates_latest_version(db_session, artifact_store):
    source = create_source(db_session)
    metadata = create_metadata().model_copy(
        update={"effective_from": datetime(2027, 1, 1, tzinfo=UTC)}
    )
    register_document(db_session, source, metadata, b"x", artifact_store=artifact_store)

    corrected = metadata.model_copy(
        update={"effective_from": datetime(2027, 2, 1, tzinfo=UTC)}
    )
    register_document(
        db_session, source, corrected, b"x", artifact_store=artifact_store
    )

    version = db_session.scalar(select(DocumentVersion))
    assert version.effective_from == datetime(2027, 2, 1, tzinfo=UTC)
    assert count_records(db_session, DocumentVersion) == 1
