import re
import uuid
from dataclasses import dataclass

from app.embeddings.base import model_slug
from app.retrieval.lexical import LEXICAL_VERSION

CHUNK_NAMESPACE = uuid.UUID("6f1d6c2e-8f3b-4c55-9a51-0d6c2a7e4b10")


@dataclass(frozen=True)
class IndexGeneration:
    """One consistent build of the vector index.

    Every point in a collection is produced by the same chunker version and
    embedding model, so a collection is never a mix of incompatible vectors.
    Changing either creates a new generation (a new collection) that is
    filled by a backfill and then swapped in, blue/green style.
    """

    chunker_name: str
    chunker_version: str
    embedding_model: str
    # Chunker parameters change the chunks, so they are part of the identity.
    chunk_params: tuple[int, ...] = ()
    contextual_header: bool = True
    prefix: str = "muqran"
    # A BM25 sparse vector next to the dense one (hybrid search). Adding it
    # changes the collection's schema, so it is part of the identity.
    lexical: bool = False

    @classmethod
    def of(
        cls,
        chunker,
        embedding_model: str,
        contextual_header: bool = True,
        prefix: str = "muqran",
        lexical: bool = False,
    ) -> "IndexGeneration":
        config = chunker.config
        return cls(
            chunker_name=chunker.name,
            chunker_version=chunker.version,
            embedding_model=embedding_model,
            chunk_params=(config.max_chars, config.min_chars, config.overlap_chars),
            contextual_header=contextual_header,
            prefix=prefix,
            lexical=lexical,
        )

    @property
    def name(self) -> str:
        header = "" if self.contextual_header else "-noctx"
        params = "".join(f"-{p}" for p in self.chunk_params)
        lexical = f"-bm25v{LEXICAL_VERSION}" if self.lexical else ""
        return (
            f"{self.chunker_name}-{self.chunker_version}{params}{header}"
            f"__{model_slug(self.embedding_model)}{lexical}"
        )

    @property
    def chunker_params(self) -> str:
        return "-".join(str(p) for p in self.chunk_params)

    @property
    def collection(self) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]", "-", f"{self.prefix}__{self.name}")


def chunk_id(
    version_id: uuid.UUID,
    chunker_name: str,
    chunker_version: str,
    chunker_params: str,
    index: int,
) -> uuid.UUID:
    """Deterministic chunk/point ID: re-indexing overwrites instead of
    duplicating, and the same ID links a Qdrant point to its PostgreSQL row."""
    return uuid.uuid5(
        CHUNK_NAMESPACE,
        f"{version_id}:{chunker_name}:{chunker_version}:{chunker_params}:{index}",
    )
