from app.embeddings import Embedder
from app.indexing.vector_index import QdrantVectorIndex
from app.retrieval.guard import PostgresAccessGuard
from app.retrieval.models import RetrievedChunk

# Extra candidates fetched because the guard may drop stale hits, so a
# lagging index copy does not shrink the result list below top_k.
GUARD_OVERFETCH = 2


class DenseRetriever:
    """Semantic search over the active, authorized chunks of one generation.

    Authorization is part of the vector query (a payload filter), so the
    top-k is computed only over chunks the user may read. Filtering after
    retrieval would both leak scores and return fewer than k results. An
    optional guard then re-checks the hits against PostgreSQL, the source of
    truth, to cover the window before Qdrant's copy is synced.

    The guard is mandatory: an unguarded retriever would serve whatever the
    derived index still says, including access that was just revoked.
    """

    name = "dense"

    def __init__(
        self,
        embedder: Embedder,
        vector_index: QdrantVectorIndex,
        guard: PostgresAccessGuard,
    ):
        if guard is None:
            raise ValueError("DenseRetriever requires an access guard")
        self.embedder = embedder
        self.vector_index = vector_index
        self.guard = guard

    def retrieve(
        self, query: str, user_groups: list[str], top_k: int = 10
    ) -> list[RetrievedChunk]:
        vector = self.embedder.embed_query(query)
        hits = self.vector_index.search(
            vector, user_groups, limit=top_k * GUARD_OVERFETCH
        )
        chunks = [RetrievedChunk.from_payload(h.id, h.score, h.payload) for h in hits]
        return self.guard.filter(chunks, user_groups)[:top_k]

    def authorize(
        self, chunks: list[RetrievedChunk], user_groups: list[str]
    ) -> list[RetrievedChunk]:
        """Re-check chunks against the source of truth, e.g. after a slow
        generation step, before anything derived from them is released."""
        return self.guard.filter(chunks, user_groups)
