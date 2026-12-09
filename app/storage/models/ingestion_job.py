import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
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
        CheckConstraint(
            "target_stage IN ('parsed', 'indexed')",
            name="ck_job_target_stage",
        ),
        # At most one active job per document version. Prevents duplicate
        # work when registration and backfill race for the same version.
        Index(
            "uq_ingestion_jobs_one_active_per_version",
            "document_version_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running', 'retrying')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id"),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)

    # The pipeline stage this job must bring the version to. Pinned at
    # creation so "completed" keeps a stable meaning across deployments.
    target_stage: Mapped[str] = mapped_column(
        String(20), default="parsed", server_default="parsed", nullable=False
    )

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
