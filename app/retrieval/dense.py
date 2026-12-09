from app.embeddings import Embedder
from app.indexing.vector_index import QdrantVectorIndex
from app.retrieval.guard import PostgresAccessGuard
from app.retrieval.models import RetrievedChunk

# Extra candidates fetched when a guard may drop stale hits, so a lagging
# index copy does not shrink the result list below top_k.
GUARD_OVERFETCH = 2


class DenseRetriever:
    """Semantic search over the active, authorized chunks of one generation.

    Authorization is part of the vector query (a payload filter), so the
    top-k is computed only over chunks the user may read. Filtering after
    retrieval would both leak scores and return fewer than k results. An
    optional guard then re-checks the hits against PostgreSQL, the source of
    truth, to cover the window before Qdrant's copy is synced.
    """

    name = "dense"

    def __init__(
        self,
        embedder: Embedder,
        vector_index: QdrantVectorIndex,
        guard: PostgresAccessGuard | None = None,
    ):
        self.embedder = embedder
        self.vector_index = vector_index
        self.guard = guard

    def retrieve(
        self, query: str, user_groups: list[str], top_k: int = 10
    ) -> list[RetrievedChunk]:
        vector = self.embedder.embed_query(query)
        limit = top_k * GUARD_OVERFETCH if self.guard else top_k
        hits = self.vector_index.search(vector, user_groups, limit=limit)
        chunks = [RetrievedChunk.from_payload(h.id, h.score, h.payload) for h in hits]

        if self.guard:
            chunks = self.guard.filter(chunks, user_groups)

        return chunks[:top_k]
