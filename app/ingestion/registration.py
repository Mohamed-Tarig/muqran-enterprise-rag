from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.connectors.base import SourceDocument
from app.ingestion.hashing import compute_content_hash
from app.ingestion.pipeline import CURRENT_TARGET_STAGE
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import (
    Document,
    DocumentVersion,
    IngestionJob,
    KnowledgeSource,
)


def register_document(
    session: Session,
    source: KnowledgeSource,
    metadata: SourceDocument,
    content: bytes,
    artifact_store: ArtifactStore,
) -> str:
    content_hash = compute_content_hash(content)

    document = session.scalar(
        select(Document)
        .where(
            Document.source_id == source.id,
            Document.external_id == metadata.external_id,
        )
        .with_for_update()
    )

    is_new = document is None

    if is_new:
        document = Document(
            source_id=source.id,
            external_id=metadata.external_id,
            title=metadata.title,
            source_uri=metadata.source_uri,
            department=metadata.department,
            document_type=metadata.document_type,
            access_groups=[metadata.access_group],
        )

        session.add(document)
        session.flush()

    else:
        document.title = metadata.title
        document.source_uri = metadata.source_uri
        document.department = metadata.department
        document.access_groups = [metadata.access_group]
        document.document_type = metadata.document_type

    latest_version = session.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )

    if latest_version and latest_version.content_hash == content_hash:
        # Metadata-only correction (e.g. the effective date moved). The
        # periodic reconcile recomputes activation from this value.
        if latest_version.effective_from != metadata.effective_from:
            latest_version.effective_from = metadata.effective_from
        session.flush()
        return "unchanged"

    next_version = latest_version.version_number + 1 if latest_version else 1

    artifact_uri = artifact_store.put(content)
    version = DocumentVersion(
        document_id=document.id,
        version_number=next_version,
        content_hash=content_hash,
        mime_type=metadata.mime_type,
        language=metadata.language,
        source_updated_at=metadata.source_updated_at,
        effective_from=metadata.effective_from,
        processing_status="pending",
        artifact_uri=artifact_uri,
    )

    session.add(version)
    session.flush()

    job = IngestionJob(
        document_version_id=version.id,
        status="pending",
        target_stage=CURRENT_TARGET_STAGE,
    )

    session.add(job)
    session.flush()

    return "created" if is_new else "updated"
