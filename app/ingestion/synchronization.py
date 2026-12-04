from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.connectors.base import SourceConnector
from app.ingestion.registration import register_document
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import KnowledgeSource


def synchronize_source(
    session: Session,
    source: KnowledgeSource,
    connector: SourceConnector,
    artifact_store: ArtifactStore,
) -> dict[str, int]:
    if not source.is_active:
        raise ValueError("Knowledge source is inactive")

    stats = {
        "discovered": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
    }

    documents = connector.list_documents()
    stats["discovered"] = len(documents)

    for metadata in documents:
        content = connector.fetch_document(metadata)

        result = register_document(
            session=session,
            source=source,
            metadata=metadata,
            content=content,
            artifact_store=artifact_store,
        )

        stats[result] += 1

    return stats


def get_or_create_source(
    session: Session,
    name: str,
    source_type: str,
    base_uri: str,
) -> KnowledgeSource:
    source = session.scalar(select(KnowledgeSource).where(KnowledgeSource.name == name))

    if source is None:
        source = KnowledgeSource(
            name=name,
            source_type=source_type,
            base_uri=base_uri,
        )

        session.add(source)
        session.flush()

    return source
