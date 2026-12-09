"""Which version of a document is served, and keeping Qdrant in line.

PostgreSQL decides (``documents.active_version_id``); Qdrant's ``is_active``
and ``access_groups`` payload are a derived copy. The worker syncs one
document after each commit; ``reconcile_index`` repairs any drift (a crash
between the two writes, ACL changes, deletions, or a version whose
``effective_from`` has just arrived) and should run periodically.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.indexing.vector_index import QdrantVectorIndex
from app.ingestion.pipeline import STAGE_INDEXED
from app.storage.models import Document, DocumentVersion

logger = logging.getLogger(__name__)


def document_fields(document: Document) -> dict:
    """Document-level metadata mirrored into every point's payload."""
    return {
        "title": document.title,
        "document_type": document.document_type,
        "department": document.department,
    }


def select_active_version(
    session: Session, document: Document, now: datetime
) -> uuid.UUID | None:
    """Newest indexed version already in effect, or None.

    A version published with a future ``effective_from`` is indexed but not
    served until that date; the previous version stays active meanwhile.
    """
    if document.is_deleted:
        return None

    return session.scalar(
        select(DocumentVersion.id)
        .where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.processing_status == STAGE_INDEXED,
            or_(
                DocumentVersion.effective_from.is_(None),
                DocumentVersion.effective_from <= now,
            ),
        )
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )


def refresh_active_version(session: Session, document: Document, now: datetime) -> bool:
    """Update ``active_version_id``; returns True if it changed."""
    active = select_active_version(session, document, now)
    if document.active_version_id == active:
        return False

    document.active_version_id = active
    session.flush()
    return True


def sync_document_from_truth(
    engine, vector_index: QdrantVectorIndex, document_id: uuid.UUID
) -> None:
    """Project one document's committed state into Qdrant.

    Reads the state at sync time under a row lock instead of using values
    captured earlier. Two workers finishing v2 and v3 cannot interleave so
    that the slower one re-activates v2: a worker changing the active version
    must take the same lock, so syncs apply in commit order and each one
    writes the latest committed state.
    """
    with Session(engine) as session, session.begin():
        document = session.scalar(
            select(Document).where(Document.id == document_id).with_for_update()
        )
        if document is None:
            # Hard-deleted row: hide every point of it.
            vector_index.sync_document(document_id, None, [])
            return
        active = None if document.is_deleted else document.active_version_id
        vector_index.sync_document(
            document.id,
            active,
            list(document.access_groups),
            document_fields(document),
        )


def reconcile_index(
    session: Session, vector_index: QdrantVectorIndex, now: datetime
) -> dict[str, int]:
    """Recompute every document's active version, sync Qdrant payload, and
    delete points of documents that no longer exist in PostgreSQL."""
    stats = {"documents": 0, "activation_changed": 0, "orphans_deleted": 0}
    known: set[str] = set()

    for document in session.scalars(select(Document).with_for_update()):
        stats["documents"] += 1
        known.add(str(document.id))
        if refresh_active_version(session, document, now):
            stats["activation_changed"] += 1
        vector_index.sync_document(
            document.id,
            document.active_version_id,
            list(document.access_groups),
            document_fields(document),
        )

    orphans = vector_index.document_ids() - known
    vector_index.delete_documents(orphans)
    stats["orphans_deleted"] = len(orphans)

    return stats
