from dataclasses import replace

from app.embeddings import Embedder
from app.indexing.vector_index import QdrantVectorIndex
from app.retrieval.dense import GUARD_OVERFETCH
from app.retrieval.expansion import QueryTranslator
from app.retrieval.guard import PostgresAccessGuard
from app.retrieval.lexical import encode_query, tokenize
from app.retrieval.models import RetrievedChunk
from app.retrieval.rerank import Reranker

MODES = ("dense", "lexical", "hybrid", "auto")


def has_identifier(query: str) -> bool:
    """A document ID or code with a digit ("HR-POL-003", "E-403")."""
    return any("-" in t and any(ch.isdigit() for ch in t) for t in tokenize(query))


class HybridRetriever:
    """Dense, lexical (BM25) or hybrid search, optionally reranked.

    - ``hybrid`` fuses a dense and a BM25 search with Reciprocal Rank Fusion
      inside Qdrant. Both searches carry the ACL filter.
    - ``auto`` routes: hybrid when the query names an identifier, dense
      otherwise. Measured end to end, BM25 helps exact-ID lookups a lot and
      slightly hurts ordinary questions (ADR-011).
    - A reranker (cross-encoder) then reads each candidate together with the
      question and reorders the top ``rerank_candidates``. It only reorders
      chunks that were already authorized: it cannot add any.
    - The PostgreSQL guard runs before reranking, so no time is spent on
      chunks that would be dropped.
    """

    def __init__(
        self,
        embedder: Embedder,
        vector_index: QdrantVectorIndex,
        guard: PostgresAccessGuard,
        mode: str = "hybrid",
        candidates: int = 30,
        reranker: Reranker | None = None,
        rerank_candidates: int = 20,
        translator: QueryTranslator | None = None,
    ):
        if guard is None:
            raise ValueError("HybridRetriever requires an access guard")
        if mode not in MODES:
            raise ValueError(f"Unknown retrieval mode {mode!r}")
        if mode != "dense" and not getattr(vector_index, "lexical", False):
            raise ValueError(f"Mode {mode!r} needs an index generation with BM25")
        self.embedder = embedder
        self.vector_index = vector_index
        self.guard = guard
        self.mode = mode
        self.candidates = candidates
        self.reranker = reranker
        self.rerank_candidates = rerank_candidates
        self.translator = translator

    @property
    def name(self) -> str:
        expanded = "+translate" if self.translator else ""
        return self.mode + expanded + ("+rerank" if self.reranker else "")

    def retrieve(
        self, query: str, user_groups: list[str], top_k: int = 10
    ) -> list[RetrievedChunk]:
        # The candidate pool does not depend on whether a reranker is on, so
        # "with" and "without" reranking compare the same candidates.
        pool = max(top_k, self.rerank_candidates)
        limit = pool * GUARD_OVERFETCH
        mode = self.mode
        if mode == "auto":
            mode = "hybrid" if has_identifier(query) else "dense"
        # Translation serves the lexical side; a dense-only search is already
        # multilingual.
        expand = self.translator is not None and mode != "dense"
        queries = self.translator.expand(query) if expand else [query]
        dense = (
            [self.embedder.embed_query(q) for q in queries] if mode != "lexical" else []
        )
        sparse = [encode_query(q) for q in queries] if mode != "dense" else []
        if len(dense) + len(sparse) == 1:
            hits = (
                self.vector_index.search(dense[0], user_groups, limit=limit)
                if dense
                else self.vector_index.search_lexical(
                    sparse[0], user_groups, limit=limit
                )
            )
        else:
            hits = self.vector_index.search_hybrid(
                dense,
                sparse,
                user_groups,
                limit=limit,
                candidates=max(self.candidates, limit),
            )
        chunks = [RetrievedChunk.from_payload(h.id, h.score, h.payload) for h in hits]
        chunks = self.guard.filter(chunks, user_groups)
        if self.reranker and chunks:
            chunks = chunks[: self.rerank_candidates]
            scores = self.reranker.score(query, [rerank_text(c) for c in chunks])
            ranked = sorted(zip(scores, chunks, strict=True), key=lambda p: -p[0])
            chunks = [replace(c, score=float(s)) for s, c in ranked]
        return chunks[:top_k]

    def authorize(
        self, chunks: list[RetrievedChunk], user_groups: list[str]
    ) -> list[RetrievedChunk]:
        return self.guard.filter(chunks, user_groups)


def rerank_text(chunk: RetrievedChunk) -> str:
    trail = " > ".join(p for p in chunk.section_path if p != chunk.title)
    header = f"{chunk.title} ({chunk.external_id})"
    return (
        f"{header}\n{trail}\n\n{chunk.text}" if trail else f"{header}\n\n{chunk.text}"
    )
