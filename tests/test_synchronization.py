from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.ingestion.connectors.base import SourceConnector, SourceDocument
from app.ingestion.synchronization import get_or_create_source, synchronize_source
from app.storage.models import Document, DocumentVersion, IngestionJob


class FakeConnector(SourceConnector):
    def __init__(self):
        self.content = b"Annual leave: 21 days"

    def list_documents(self):
        return [
            SourceDocument(
                external_id="HR-001",
                title="Leave Policy",
                source_uri="file:///sources/leave.md",
                department="HR",
                language="en",
                access_group="all_employees",
                mime_type="text/markdown",
                source_updated_at=datetime.now(UTC),
            )
        ]

    def fetch_document(self, document):
        return self.content


def create_source(session):
    return get_or_create_source(
        session,
        name="Test Corporate",
        source_type="filesystem",
        base_uri="file:///sources/corporate",
    )


def test_first_synchronization(db_session, artifact_store):
    source = create_source(db_session)
    connector = FakeConnector()
    stats = synchronize_source(
        db_session, source, connector, artifact_store=artifact_store
    )
    assert stats == {"discovered": 1, "created": 1, "updated": 0, "unchanged": 0}


def test_repeated_synchronization(db_session, artifact_store):
    source = create_source(db_session)
    connector = FakeConnector()
    synchronize_source(db_session, source, connector, artifact_store=artifact_store)
    stats = synchronize_source(
        db_session, source, connector, artifact_store=artifact_store
    )
    assert stats["unchanged"] == 1
    assert stats["created"] == 0
    assert stats["updated"] == 0
    for model in [Document, DocumentVersion, IngestionJob]:
        count = db_session.scalar(select(func.count()).select_from(model))
        assert count == 1


def test_synchronization_detects_update(db_session, artifact_store):
    source = create_source(db_session)
    connector = FakeConnector()
    synchronize_source(db_session, source, connector, artifact_store=artifact_store)
    connector.content = b"Annual leave: 30 days"
    stats = synchronize_source(
        db_session, source, connector, artifact_store=artifact_store
    )
    assert stats["updated"] == 1
    assert stats["created"] == 0
    for model in [DocumentVersion, IngestionJob]:
        count = db_session.scalar(select(func.count()).select_from(model))
        assert count == 2


def test_inactive_source_rejected(db_session, artifact_store):
    source = create_source(db_session)
    source.is_active = False
    connector = FakeConnector()
    with pytest.raises(ValueError, match="inactive"):
        synchronize_source(db_session, source, connector, artifact_store=artifact_store)


def test_source_registration_is_idempotent(db_session):
    source_a = create_source(db_session)
    source_b = create_source(db_session)
    assert source_a.id == source_b.id
