from qdrant_client import QdrantClient

from app.chunking import ChunkerConfig, create_chunker
from app.core.config import Settings
from app.embeddings import OllamaEmbedder
from app.indexing.generation import IndexGeneration
from app.indexing.indexer import Indexer
from app.indexing.vector_index import QdrantVectorIndex


def build_indexer(
    settings: Settings,
    *,
    chunker_name: str | None = None,
    embedding_model: str | None = None,
    contextual_header: bool | None = None,
    collection_prefix: str | None = None,
    lexical: bool | None = None,
    qdrant_client: QdrantClient | None = None,
) -> Indexer:
    """Indexer for the configured generation; keyword overrides are used by
    experiments to build alternative generations side by side."""
    chunker = create_chunker(
        chunker_name or settings.chunker,
        ChunkerConfig(
            max_chars=settings.chunk_max_chars,
            min_chars=settings.chunk_min_chars,
            overlap_chars=settings.chunk_overlap_chars,
        ),
    )
    embedder = OllamaEmbedder(
        embedding_model or settings.embedding_model, base_url=settings.ollama_url
    )
    header = (
        settings.contextual_header if contextual_header is None else contextual_header
    )
    client = qdrant_client or QdrantClient(url=settings.qdrant_url, timeout=30)

    generation = IndexGeneration.of(
        chunker,
        embedder.model,
        contextual_header=header,
        prefix=collection_prefix or settings.qdrant_collection_prefix,
        lexical=settings.index_lexical if lexical is None else lexical,
    )
    return Indexer(
        chunker=chunker,
        embedder=embedder,
        vector_index=QdrantVectorIndex(
            client, generation.collection, lexical=generation.lexical
        ),
        generation=generation,
    )
