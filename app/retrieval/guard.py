import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.retrieval.models import RetrievedChunk
from app.storage.models import Document


class PostgresAccessGuard:
    """Re-checks vector hits against PostgreSQL before they are returned.

    The Qdrant filter is the first line (it keeps top-k correct); this is the
    authoritative second line. Qdrant's ACL and activation flags are a copy
    that can lag behind (a revoked group, a deleted document, a newer active
    version not yet synced). A hit survives only if, in PostgreSQL right now,
    its document exists, is not deleted, is readable by the user, and the hit
    belongs to the document's active version.
    """

    def __init__(self, engine):
        self.engine = engine

    def filter(
        self, chunks: list[RetrievedChunk], user_groups: list[str]
    ) -> list[RetrievedChunk]:
        if not chunks:
            return []

        groups = set(user_groups)
        document_ids = {uuid.UUID(c.payload["document_id"]) for c in chunks}
        with Session(self.engine) as session:
            rows = session.execute(
                select(
                    Document.id,
                    Document.access_groups,
                    Document.active_version_id,
                    Document.is_deleted,
                ).where(Document.id.in_(document_ids))
            ).all()

        servable = {
            str(document_id): str(active_version_id)
            for document_id, access_groups, active_version_id, is_deleted in rows
            if not is_deleted and active_version_id and groups & set(access_groups)
        }
        return [
            c
            for c in chunks
            if servable.get(c.payload["document_id"]) == c.payload["version_id"]
        ]
