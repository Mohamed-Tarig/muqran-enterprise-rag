import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.indexing.indexer import IndexedChunk
from app.storage.models import DocumentChunk


def replace_chunks(
    session: Session,
    version_id: uuid.UUID,
    chunker_name: str,
    chunker_version: str,
    chunker_params: str,
    chunks: list[IndexedChunk],
) -> None:
    """Store a version's chunks for one chunker configuration, replacing the
    rows of that configuration only."""
    session.execute(
        delete(DocumentChunk).where(
            DocumentChunk.document_version_id == version_id,
            DocumentChunk.chunker_name == chunker_name,
            DocumentChunk.chunker_version == chunker_version,
            DocumentChunk.chunker_params == chunker_params,
        )
    )
    session.add_all(
        DocumentChunk(
            id=item.id,
            document_version_id=version_id,
            chunker_name=chunker_name,
            chunker_version=chunker_version,
            chunker_params=chunker_params,
            chunk_index=item.chunk.chunk_index,
            text=item.chunk.text,
            section_path=list(item.chunk.section_path),
            block_types=list(item.chunk.block_types),
            page_start=item.chunk.page_start,
            page_end=item.chunk.page_end,
        )
        for item in chunks
    )
    session.flush()
