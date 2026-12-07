from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.ingestion.normalization import NORMALIZATION_VERSION
from app.ingestion.parsers.models import ParsedDocument
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import DocumentVersion


def persist_parsed_document(
    session: Session,
    version: DocumentVersion,
    document: ParsedDocument,
    artifact_store: ArtifactStore,
) -> str:
    if not any(block.text.strip() for block in document.blocks):
        raise ValueError("Parsed document contains no content")

    content = document.model_dump_json().encode("utf-8")

    artifact_uri = artifact_store.put(content)

    version.parsed_artifact_uri = artifact_uri
    version.parser_name = document.parser_name
    version.parser_version = document.parser_version
    version.normalization_version = NORMALIZATION_VERSION
    version.parsed_at = datetime.now(UTC)

    session.flush()

    return artifact_uri


def load_parsed_document(
    artifact_uri: str,
    artifact_store: ArtifactStore,
) -> ParsedDocument:
    content = artifact_store.get(artifact_uri)

    return ParsedDocument.model_validate_json(content)
