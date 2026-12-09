from app.chunking.models import Chunk, Chunker, ChunkerConfig
from app.chunking.recursive import RecursiveChunker
from app.chunking.structure import StructureAwareChunker

CHUNKERS: dict[str, type] = {
    RecursiveChunker.name: RecursiveChunker,
    StructureAwareChunker.name: StructureAwareChunker,
}


def create_chunker(name: str, config: ChunkerConfig | None = None) -> Chunker:
    try:
        return CHUNKERS[name](config)
    except KeyError:
        raise ValueError(f"Unknown chunker: {name}") from None


__all__ = [
    "CHUNKERS",
    "Chunk",
    "Chunker",
    "ChunkerConfig",
    "RecursiveChunker",
    "StructureAwareChunker",
    "create_chunker",
]
