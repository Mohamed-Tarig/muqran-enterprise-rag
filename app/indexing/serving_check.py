"""Is the serving index able to answer for every document right now?

Connectivity is not readiness. After a configuration switch to a new index
generation, Qdrant is reachable while the new collection is missing, has the
wrong schema, or is still being backfilled; documents would silently vanish
from answers. The API reports not ready until the collection exists with the
expected vectors and every version PostgreSQL serves is in it.
"""

import time
from dataclasses import dataclass

from qdrant_client import models
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.indexing.vector_index import LEXICAL, QdrantVectorIndex
from app.storage.models import Document


@dataclass(frozen=True)
class IndexStatus:
    ready: bool
    reason: str = ""
    missing_versions: int = 0


def check_serving_index(engine, index: QdrantVectorIndex) -> IndexStatus:
    client = index.client
    if not client.collection_exists(index.collection):
        return IndexStatus(False, "collection_missing")
    params = client.get_collection(index.collection).config.params
    if index.lexical and LEXICAL not in (params.sparse_vectors or {}):
        return IndexStatus(False, "bm25_vector_missing")

    with Session(engine) as session:
        expected = {
            str(v)
            for v in session.scalars(
                select(Document.active_version_id).where(
                    Document.is_deleted.is_(False),
                    Document.active_version_id.is_not(None),
                )
            )
        }
    served: set[str] = set()
    offset = None
    while True:
        points, offset = client.scroll(
            index.collection,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="is_active", match=models.MatchValue(value=True)
                    )
                ]
            ),
            limit=1000,
            offset=offset,
            with_payload=["version_id"],
            with_vectors=False,
        )
        served.update(p.payload["version_id"] for p in points if p.payload)
        if offset is None:
            break
    missing = expected - served
    if missing:
        return IndexStatus(False, "active_versions_not_indexed", len(missing))
    return IndexStatus(True)


class CachedIndexCheck:
    """Readiness probes run every few seconds; the coverage scan does not
    need to."""

    def __init__(self, engine, index: QdrantVectorIndex, ttl_seconds: float = 30.0):
        self.engine = engine
        self.index = index
        self.ttl = ttl_seconds
        self._status: IndexStatus | None = None
        self._checked_at = 0.0

    def __call__(self) -> IndexStatus:
        now = time.monotonic()
        if self._status is None or now - self._checked_at > self.ttl:
            self._status = check_serving_index(self.engine, self.index)
            self._checked_at = now
        return self._status
