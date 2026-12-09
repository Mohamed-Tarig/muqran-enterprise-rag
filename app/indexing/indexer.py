import uuid
from dataclasses import dataclass
from datetime import datetime

from qdrant_client import models

from app.chunking import Chunk, Chunker
from app.embeddings import Embedder
from app.indexing.generation import IndexGeneration, chunk_id
from app.indexing.vector_index import LEXICAL, QdrantVectorIndex
from app.ingestion.parsers.models import ParsedDocument
from app.retrieval.lexical import encode_document


@dataclass(frozen=True)
class VersionMetadata:
    """Document/version fields copied into every point's payload."""

    document_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    external_id: str
    title: str
    department: str
    language: str | None
    document_type: str | None
    access_groups: list[str]
    effective_from: datetime | None
    # Re-indexing the currently served version must keep it visible.
    is_active: bool = False


@dataclass(frozen=True)
class IndexedChunk:
    id: uuid.UUID
    chunk: Chunk


def compose_embedding_text(title: str, chunk: Chunk, contextual_header: bool) -> str:
    """Text that gets embedded. With a contextual header, a chunk like
    "G1–G4 | 25 days" carries its document title and section, which the
    bare chunk text does not."""
    if not contextual_header:
        return chunk.text

    trail = " > ".join(part for part in chunk.section_path if part != title)
    header = f"{title}\n{trail}" if trail else title
    return f"{header}\n\n{chunk.text}"


class Indexer:
    """Chunk → embed → upsert for one index generation."""

    def __init__(
        self,
        chunker: Chunker,
        embedder: Embedder,
        vector_index: QdrantVectorIndex,
        generation: IndexGeneration,
    ):
        if (generation.chunker_name, generation.embedding_model) != (
            chunker.name,
            embedder.model,
        ):
            raise ValueError("Generation does not match chunker and embedder")
        if vector_index.collection != generation.collection:
            raise ValueError("Vector index collection does not match generation")

        self.chunker = chunker
        self.embedder = embedder
        self.vector_index = vector_index
        self.generation = generation
        self.contextual_header = generation.contextual_header

    def ensure_ready(self) -> None:
        self.vector_index.ensure_collection(self.embedder.dimension)

    def index_version(
        self, metadata: VersionMetadata, document: ParsedDocument
    ) -> list[IndexedChunk]:
        """Write the version's points.

        A new version's points are written with ``is_active=False`` and become
        visible only when activation flips the flag, after PostgreSQL has
        committed the new active version. Re-indexing the active version keeps
        ``is_active=True`` so it never disappears mid-way.
        """
        chunks = self.chunker.chunk(document)
        if not chunks:
            raise ValueError("Chunker produced no chunks")

        indexed = [
            IndexedChunk(
                id=chunk_id(
                    metadata.version_id,
                    self.chunker.name,
                    self.chunker.version,
                    self.generation.chunker_params,
                    chunk.chunk_index,
                ),
                chunk=chunk,
            )
            for chunk in chunks
        ]
        vectors = self.embedder.embed_documents(
            [
                compose_embedding_text(
                    metadata.title, item.chunk, self.contextual_header
                )
                for item in indexed
            ]
        )

        points = [
            models.PointStruct(
                id=str(item.id),
                vector=self._vectors(metadata, item.chunk, vector),
                payload=_payload(metadata, item.chunk),
            )
            for item, vector in zip(indexed, vectors, strict=True)
        ]
        self.vector_index.replace_version(metadata.version_id, points)

        return indexed

    def _vectors(self, metadata: VersionMetadata, chunk: Chunk, dense: list[float]):
        if not self.generation.lexical:
            return dense
        sparse = encode_document(lexical_text(metadata, chunk))
        return {
            "": dense,
            LEXICAL: models.SparseVector(indices=sparse.indices, values=sparse.values),
        }


def lexical_text(metadata: VersionMetadata, chunk: Chunk) -> str:
    """What BM25 sees: the document ID (so "OPS-POL-002" matches exactly),
    the title and section trail, and the chunk text."""
    return "\n".join(
        [metadata.external_id, compose_embedding_text(metadata.title, chunk, True)]
    )


def _payload(metadata: VersionMetadata, chunk: Chunk) -> dict:
    return {
        "document_id": str(metadata.document_id),
        "version_id": str(metadata.version_id),
        "version_number": metadata.version_number,
        "external_id": metadata.external_id,
        "title": metadata.title,
        "department": metadata.department,
        "document_type": metadata.document_type,
        "language": metadata.language,
        "access_groups": list(metadata.access_groups),
        "effective_from": (
            metadata.effective_from.isoformat() if metadata.effective_from else None
        ),
        "is_active": metadata.is_active,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "section_path": list(chunk.section_path),
        "block_types": list(chunk.block_types),
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
    }
