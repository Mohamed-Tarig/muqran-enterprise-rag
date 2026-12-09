from app.core.config import Settings
from app.retrieval.guard import PostgresAccessGuard
from app.retrieval.hybrid import HybridRetriever


def build_retriever(settings: Settings, indexer, engine, llm=None) -> HybridRetriever:
    """The configured retrieval pipeline over the indexer's generation.

    ``llm`` is used for bilingual query expansion when it is enabled; the
    answer model is reused, so no second model competes for the GPU.
    """
    translator = None
    if settings.retrieval_translate and llm is not None:
        from app.retrieval.expansion import QueryTranslator

        translator = QueryTranslator(llm)
    reranker = None
    if settings.rerank_model:
        from app.retrieval.rerank import CrossEncoderReranker

        reranker = CrossEncoderReranker(settings.rerank_model)
    return HybridRetriever(
        indexer.embedder,
        indexer.vector_index,
        PostgresAccessGuard(engine),
        mode=settings.retrieval_mode,
        candidates=settings.retrieval_candidates,
        reranker=reranker,
        rerank_candidates=settings.rerank_candidates,
        translator=translator,
    )
