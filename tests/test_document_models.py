from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.storage.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)


def create_source(db_session):
    source = KnowledgeSource(
        name="Corporate Docs",
        source_type="filesystem",
        base_uri="sources/corporate/",
    )
    db_session.add(source)
    db_session.flush()
    return source


def create_document(db_session, source, external_id="HR-POL-001"):
    document = Document(
        source_id=source.id,
        external_id=external_id,
        title="Annual Leave Policy",
        source_uri="sources/corporate/leave.pdf",
        department="HR",
    )
    db_session.add(document)
    db_session.flush()
    return document


def create_version(db_session, document, version_number=1):
    version = DocumentVersion(
        document_id=document.id,
        version_number=version_number,
        content_hash="a" * 64,
        mime_type="application/pdf",
        language="en",
        source_updated_at=datetime.now(UTC),
    )
    db_session.add(version)
    db_session.flush()
    return version


def test_valid_document_registration(db_session):
    source = create_source(db_session)
    document = create_document(db_session, source)
    version = create_version(db_session, document)

    assert source.id is not None
    assert document.source_id == source.id
    assert version.document_id == document.id
    assert version.processing_status == "pending"
    assert document.active_version_id is None
    assert version.chunk_count == 0


def test_duplicate_document_rejected(db_session):
    source = create_source(db_session)
    create_document(db_session, source)

    with pytest.raises(IntegrityError) as exc:
        create_document(db_session, source)

    assert exc.value.orig.diag.constraint_name == "uq_documents_source_external"


def test_duplicate_version_rejected(db_session):
    source = create_source(db_session)
    document = create_document(db_session, source)
    create_version(db_session, document)

    with pytest.raises(IntegrityError) as exc:
        create_version(db_session, document)

    assert exc.value.orig.diag.constraint_name == "uq_document_version_number"


def test_active_version_ownership(db_session):
    source = create_source(db_session)

    document_a = create_document(db_session, source, "HR-POL-001")
    document_b = create_document(db_session, source, "HR-POL-002")

    version_a = create_version(db_session, document_a)
    version_b = create_version(db_session, document_b)

    version_a.processing_status = "indexed"
    version_b.processing_status = "indexed"

    document_a.active_version_id = version_a.id
    db_session.flush()

    assert document_a.active_version_id == version_a.id

    document_a.active_version_id = version_b.id

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert exc.value.orig.diag.constraint_name == "fk_documents_active_version"


def test_invalid_processing_status_rejected(db_session):
    source = create_source(db_session)
    document = create_document(db_session, source)
    version = create_version(db_session, document)

    version.processing_status = "invalid_status"

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert exc.value.orig.diag.constraint_name == "ck_version_processing_status"


def test_retry_limit_enforced(db_session):
    source = create_source(db_session)
    document = create_document(db_session, source)
    version = create_version(db_session, document)

    job = IngestionJob(
        document_version_id=version.id,
        status="running",
        attempt_count=4,
        max_attempts=3,
    )

    db_session.add(job)

    with pytest.raises(IntegrityError) as exc:
        db_session.flush()

    assert exc.value.orig.diag.constraint_name == "ck_job_attempt_limit"
