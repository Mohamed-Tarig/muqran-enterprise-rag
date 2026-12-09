import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.models.base import Base


class DocumentChunk(Base):
    """Chunk text and provenance. PostgreSQL is the source of truth; vector
    points in Qdrant are derived from these rows and can be rebuilt."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id",
            "chunker_name",
            "chunker_version",
            "chunker_params",
            "chunk_index",
            name="uq_document_chunk_position",
        ),
        CheckConstraint("chunk_index >= 0", name="ck_chunk_index_nonnegative"),
    )

    # Deterministic: uuid5(version, chunker, chunker version, params, index).
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunker_name: Mapped[str] = mapped_column(String(50), nullable=False)
    chunker_version: Mapped[str] = mapped_column(String(20), nullable=False)
    # Chunker parameters (e.g. "1000-200-150"): different sizes are
    # different chunk sets and must not overwrite each other.
    chunker_params: Mapped[str] = mapped_column(String(50), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    section_path: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list
    )
    block_types: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), nullable=False, default=list
    )
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
