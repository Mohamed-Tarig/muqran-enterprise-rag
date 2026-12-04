import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.models.base import Base


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'retrying', 'completed', 'failed')",
            name="ck_job_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_job_attempt_count",
        ),
        CheckConstraint(
            "max_attempts > 0",
            name="ck_job_max_attempts",
        ),
        CheckConstraint(
            "attempt_count <= max_attempts",
            name="ck_job_attempt_limit",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id"),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)

    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
