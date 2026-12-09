from app.core.config import Settings
from app.retrieval.guard import PostgresAccessGuard
from app.retrieval.hybrid import HybridRetriever


def build_retriever(
    settings: Settings, indexer, engine, translate_model: str | None = None
) -> HybridRetriever:
    """The configured retrieval pipeline over the indexer's generation.

    Query translation uses the answer model by default (no second model
    competes for the GPU), through its own short-deadline client.
    """
    translator = None
    if settings.retrieval_translate:
        from app.retrieval.expansion import build_translator

        translator = build_translator(
            translate_model or settings.generation_model,
            settings.ollama_url,
            settings.translation_timeout_seconds,
        )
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
