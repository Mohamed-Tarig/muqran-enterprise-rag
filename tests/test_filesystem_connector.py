import json

import pytest

from app.ingestion.connectors.filesystem import FilesystemConnector


@pytest.fixture
def knowledge_source(tmp_path):
    content = "Annual leave: 21 days"

    (tmp_path / "leave.md").write_text(content, encoding="utf-8")

    manifest = {
        "documents": [
            {
                "external_id": "HR-001",
                "title": "Leave Policy",
                "path": "leave.md",
                "department": "HR",
                "language": "en",
                "access_group": "all_employees",
                "source_updated_at": "2026-12-04T10:00:00Z",
            }
        ]
    }

    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    return tmp_path


def test_list_documents(knowledge_source):
    connector = FilesystemConnector(knowledge_source)

    documents = connector.list_documents()

    assert len(documents) == 1
    assert documents[0].external_id == "HR-001"
    assert documents[0].mime_type == "text/markdown"


def test_fetch_document(knowledge_source):
    connector = FilesystemConnector(knowledge_source)

    document = connector.list_documents()[0]

    assert connector.fetch_document(document) == (b"Annual leave: 21 days")


def test_path_traversal_rejected(knowledge_source):
    connector = FilesystemConnector(knowledge_source)

    document = connector.list_documents()[0]

    invalid_document = document.model_copy(update={"source_uri": "/etc/passwd"})

    with pytest.raises(ValueError):
        connector.fetch_document(invalid_document)

    outside_document = document.model_copy(update={"source_uri": "file:///etc/passwd"})

    with pytest.raises(ValueError, match="Path outside"):
        connector.fetch_document(outside_document)


def test_missing_file_detected(knowledge_source):
    connector = FilesystemConnector(knowledge_source)

    document = connector.list_documents()[0]

    (knowledge_source / "leave.md").unlink()

    with pytest.raises(FileNotFoundError):
        connector.fetch_document(document)
