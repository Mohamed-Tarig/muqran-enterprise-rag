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
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.models.base import Base


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_version_number",
        ),
        UniqueConstraint(
            "document_id",
            "id",
            name="uq_document_version_identity",
        ),
        CheckConstraint(
            "version_number > 0",
            name="ck_version_number_positive",
        ),
        CheckConstraint(
            "chunk_count >= 0",
            name="ck_chunk_count_nonnegative",
        ),
        CheckConstraint(
            "processing_status IN ('pending', 'parsed', 'indexed', 'failed')",
            name="ck_version_processing_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id"),
        nullable=False,
    )

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)

    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)

    language: Mapped[str | None] = mapped_column(String(20), nullable=True)

    source_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    effective_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    processing_status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False
    )

    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)

    parser_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    parser_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    normalization_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    parsed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Index generation (chunker + embedding model) the chunk_count refers to.
    index_generation: Mapped[str | None] = mapped_column(String(200), nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
