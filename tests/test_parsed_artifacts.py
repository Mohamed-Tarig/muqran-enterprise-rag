from datetime import UTC, datetime

import pytest

from app.ingestion.hashing import compute_content_hash
from app.ingestion.normalization import (
    NORMALIZATION_VERSION,
    normalize_document,
)
from app.ingestion.parsed_artifacts import (
    load_parsed_document,
    persist_parsed_document,
)
from app.ingestion.parsers.markdown import MarkdownParser
from app.ingestion.parsers.models import ParsedDocument
from app.storage.models import (
    Document,
    DocumentVersion,
    KnowledgeSource,
)


@pytest.fixture
def raw_content():
    return """# سياسة الإجازات

يستحق الموظف 21 يوماً من الإجازة السنوية.

| النوع | الأيام |
| --- | --- |
| سنوية | 21 |
""".encode()


@pytest.fixture
def parsed_document(raw_content):
    parsed = MarkdownParser().parse(
        raw_content,
        "text/markdown",
        "ar",
    )

    return normalize_document(parsed)


@pytest.fixture
def document_version(db_session, artifact_store, raw_content):
    source = KnowledgeSource(
        name="Parsed Artifact Test Source",
        source_type="filesystem",
        base_uri="file:///test/parsed",
    )

    db_session.add(source)
    db_session.flush()

    document = Document(
        source_id=source.id,
        external_id="PARSED-001",
        title="Leave Policy",
        source_uri="file:///test/leave.md",
        department="HR",
    )

    db_session.add(document)
    db_session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        content_hash=compute_content_hash(raw_content),
        mime_type="text/markdown",
        language="ar",
        source_updated_at=datetime.now(UTC),
        artifact_uri=artifact_store.put(raw_content),
    )

    db_session.add(version)
    db_session.flush()

    return version


def test_persist_parsed_document(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
):
    uri = persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    assert artifact_store.exists(uri)
    assert document_version.parsed_artifact_uri == uri
    assert document_version.parsed_at is not None


def test_parsed_document_round_trip(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
):
    uri = persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    restored = load_parsed_document(uri, artifact_store)

    assert restored == parsed_document
    assert restored.language == "ar"
    assert restored.blocks[0].text == "سياسة الإجازات"

    table = restored.blocks[-1]

    assert table.table_rows == [
        ["النوع", "الأيام"],
        ["سنوية", "21"],
    ]


def test_processing_metadata_persisted(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
):
    persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    db_session.refresh(document_version)

    assert document_version.parser_name == "markdown-it"
    assert document_version.parser_version == "1.0"
    assert document_version.normalization_version == NORMALIZATION_VERSION
    assert document_version.parsed_at is not None


def test_raw_artifact_remains_unchanged(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
    raw_content,
):
    original_uri = document_version.artifact_uri
    original_hash = document_version.content_hash

    persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    assert document_version.artifact_uri == original_uri
    assert document_version.content_hash == original_hash
    assert artifact_store.get(original_uri) == raw_content

    assert document_version.parsed_artifact_uri != original_uri


def test_parsed_artifact_deduplication(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
):
    uri_a = persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    uri_b = persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    assert uri_a == uri_b

    files = [path for path in artifact_store.root_path.rglob("*") if path.is_file()]

    assert len(files) == 2


def test_empty_parsed_document_rejected(
    db_session,
    artifact_store,
    document_version,
):
    document = ParsedDocument(
        parser_name="test",
        parser_version="1.0",
        mime_type="text/markdown",
        blocks=[],
    )

    with pytest.raises(ValueError, match="no content"):
        persist_parsed_document(
            db_session,
            document_version,
            document,
            artifact_store,
        )

    assert document_version.parsed_artifact_uri is None
    assert document_version.parsed_at is None


def test_parsing_does_not_mark_version_indexed(
    db_session,
    artifact_store,
    document_version,
    parsed_document,
):
    persist_parsed_document(
        db_session,
        document_version,
        parsed_document,
        artifact_store,
    )

    assert document_version.processing_status == "pending"
    assert document_version.indexed_at is None
    assert document_version.chunk_count == 0
