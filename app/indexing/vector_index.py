import uuid
from dataclasses import dataclass

from qdrant_client import QdrantClient, models


@dataclass(frozen=True)
class SearchHit:
    id: str
    score: float
    payload: dict


LEXICAL = "bm25"

KEYWORD_FIELDS = (
    "document_id",
    "version_id",
    "external_id",
    "access_groups",
    "language",
    "department",
)


class QdrantVectorIndex:
    """Thin wrapper over one Qdrant collection.

    Payload carries everything needed to filter at query time: the ACL
    (``access_groups``) and whether the point belongs to the document's
    active version (``is_active``). Filtering happens inside the vector
    search, so unauthorized chunks are never returned, not filtered later.
    """

    def __init__(self, client: QdrantClient, collection: str, lexical: bool = False):
        self.client = client
        self.collection = collection
        self.lexical = lexical

    def ensure_collection(self, dimension: int) -> None:
        if self.client.collection_exists(self.collection):
            info = self.client.get_collection(self.collection)
            existing = info.config.params.vectors.size
            if existing != dimension:
                raise ValueError(
                    f"Collection {self.collection} has dimension {existing}, "
                    f"embedder produces {dimension}"
                )
            sparse = info.config.params.sparse_vectors or {}
            if self.lexical and LEXICAL not in sparse:
                raise ValueError(f"Collection {self.collection} has no BM25 vector")
            return

        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(
                size=dimension, distance=models.Distance.COSINE
            ),
            # IDF is computed by Qdrant over the collection; points store
            # only the term-frequency part.
            sparse_vectors_config=(
                {LEXICAL: models.SparseVectorParams(modifier=models.Modifier.IDF)}
                if self.lexical
                else None
            ),
        )
        for field in KEYWORD_FIELDS:
            self.client.create_payload_index(
                self.collection, field, models.PayloadSchemaType.KEYWORD
            )
        self.client.create_payload_index(
            self.collection, "is_active", models.PayloadSchemaType.BOOL
        )

    def replace_version(
        self, version_id: uuid.UUID, points: list[models.PointStruct]
    ) -> None:
        """Upsert a version's points, then delete its leftovers (e.g. when a
        new chunker run produced fewer chunks). Upsert-then-delete never
        leaves the version with zero points mid-way."""
        if points:
            self.client.upsert(self.collection, points=points, wait=True)

        self.client.delete(
            self.collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[_match("version_id", str(version_id))],
                    must_not=[
                        models.HasIdCondition(has_id=[point.id for point in points])
                    ],
                )
            ),
            wait=True,
        )

    def sync_document(
        self,
        document_id: uuid.UUID,
        active_version_id: uuid.UUID | None,
        access_groups: list[str],
        document_fields: dict | None = None,
    ) -> None:
        """Make Qdrant payload match PostgreSQL for one document.

        ``document_fields`` are document-level metadata (title, type) copied
        to every point, so metadata edits propagate without re-embedding.
        """
        document = _match("document_id", str(document_id))
        shared = {"access_groups": access_groups, **(document_fields or {})}

        if active_version_id is None:
            self._set({**shared, "is_active": False}, models.Filter(must=[document]))
            return

        active = _match("version_id", str(active_version_id))
        self._set(
            {**shared, "is_active": False},
            models.Filter(must=[document], must_not=[active]),
        )
        self._set(
            {**shared, "is_active": True},
            models.Filter(must=[document, active]),
        )

    def search(
        self,
        vector: list[float],
        access_groups: list[str],
        limit: int = 10,
        active_only: bool = True,
    ) -> list[SearchHit]:
        if not access_groups:
            return []
        response = self.client.query_points(
            self.collection,
            query=vector,
            query_filter=_servable(access_groups, active_only),
            limit=limit,
            with_payload=True,
        )
        return _hits(response)

    def search_lexical(
        self, sparse, access_groups: list[str], limit: int = 10
    ) -> list[SearchHit]:
        if not access_groups:
            return []
        response = self.client.query_points(
            self.collection,
            query=_sparse(sparse),
            using=LEXICAL,
            query_filter=_servable(access_groups),
            limit=limit,
            with_payload=True,
        )
        return _hits(response)

    def search_hybrid(
        self,
        dense: list[list[float]],
        sparse: list,
        access_groups: list[str],
        limit: int = 10,
        candidates: int = 30,
    ) -> list[SearchHit]:
        """Several dense and BM25 searches (e.g. a question and its
        translation) fused by Reciprocal Rank Fusion, in one query. The ACL
        filter is inside every search: fusion only sees chunks the user may
        read."""
        if not access_groups:
            return []
        allowed = _servable(access_groups)
        prefetch = [
            models.Prefetch(query=vector, filter=allowed, limit=candidates)
            for vector in dense
        ] + [
            models.Prefetch(
                query=_sparse(vector), using=LEXICAL, filter=allowed, limit=candidates
            )
            for vector in sparse
        ]
        response = self.client.query_points(
            self.collection,
            prefetch=prefetch,
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            query_filter=allowed,
            limit=limit,
            with_payload=True,
        )
        return _hits(response)

    def document_ids(self) -> set[str]:
        """Distinct document IDs present in the collection (scrolls payload)."""
        ids: set[str] = set()
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection,
                limit=1000,
                offset=offset,
                with_payload=["document_id"],
                with_vectors=False,
            )
            ids.update(p.payload["document_id"] for p in points if p.payload)
            if offset is None:
                return ids

    def delete_documents(self, document_ids: set[str]) -> None:
        if not document_ids:
            return
        self.client.delete(
            self.collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchAny(any=sorted(document_ids)),
                        )
                    ]
                )
            ),
            wait=True,
        )

    def count(self) -> int:
        return self.client.count(self.collection, exact=True).count

    def delete_collection(self) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)

    def _set(self, payload: dict, selector: models.Filter) -> None:
        self.client.set_payload(
            self.collection,
            payload=payload,
            points=models.FilterSelector(filter=selector),
            wait=True,
        )


def _match(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _servable(access_groups: list[str], active_only: bool = True) -> models.Filter:
    conditions = [
        models.FieldCondition(
            key="access_groups", match=models.MatchAny(any=access_groups)
        )
    ]
    if active_only:
        conditions.append(
            models.FieldCondition(key="is_active", match=models.MatchValue(value=True))
        )
    return models.Filter(must=conditions)


def _sparse(vector) -> models.SparseVector:
    return models.SparseVector(indices=vector.indices, values=vector.values)


def _hits(response) -> list[SearchHit]:
    return [
        SearchHit(id=str(point.id), score=point.score, payload=point.payload or {})
        for point in response.points
    ]
