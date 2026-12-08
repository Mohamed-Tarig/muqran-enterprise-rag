"""pin job target stage, add parsed status, one active job per version

Revision ID: b7e41a2c9d10
Revises: 9d3c9c1f6be9
Create Date: 2026-12-09 12:00:00

See docs/adr/007-ingestion-job-lifecycle.md.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "b7e41a2c9d10"
down_revision: str | Sequence[str] | None = "9d3c9c1f6be9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_STATUSES = "status IN ('pending', 'running', 'retrying')"


def upgrade() -> None:
    # 1. Pin a target stage on every job. Existing jobs were created when the
    #    pipeline ended at parsing, so they target "parsed" (server_default
    #    backfills existing rows in the same statement).
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "target_stage",
            sa.String(length=20),
            nullable=False,
            server_default="parsed",
        ),
    )
    op.create_check_constraint(
        "ck_job_target_stage",
        "ingestion_jobs",
        "target_stage IN ('parsed', 'indexed')",
    )

    # 2. Version status now means "furthest stage reached". Add "parsed",
    #    drop the never-used "processing" (job status covers in-flight work).
    op.drop_constraint(
        "ck_version_processing_status", "document_versions", type_="check"
    )
    op.execute(
        "UPDATE document_versions SET processing_status = 'pending' "
        "WHERE processing_status = 'processing'"
    )
    # Versions that already hold a parse checkpoint have reached "parsed".
    op.execute(
        "UPDATE document_versions SET processing_status = 'parsed' "
        "WHERE processing_status = 'pending' AND parsed_artifact_uri IS NOT NULL"
    )
    # Versions whose only jobs ended in terminal failure are "failed", so a
    # default backfill does not silently re-queue them.
    op.execute(
        """
        UPDATE document_versions v SET processing_status = 'failed'
        WHERE v.processing_status = 'pending'
          AND EXISTS (SELECT 1 FROM ingestion_jobs j
                      WHERE j.document_version_id = v.id AND j.status = 'failed')
          AND NOT EXISTS (SELECT 1 FROM ingestion_jobs j
                          WHERE j.document_version_id = v.id
                            AND j.status <> 'failed')
        """
    )
    op.create_check_constraint(
        "ck_version_processing_status",
        "document_versions",
        "processing_status IN ('pending', 'parsed', 'indexed', 'failed')",
    )

    # 3. Refuse to proceed if duplicates already exist; creating the unique
    #    index would fail anyway, but with a far less helpful message.
    #    (Skipped in offline --sql mode, where no connection exists.)
    if not context.is_offline_mode():
        _assert_no_duplicate_active_jobs()

    op.create_index(
        "uq_ingestion_jobs_one_active_per_version",
        "ingestion_jobs",
        ["document_version_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE_STATUSES),
    )


def _assert_no_duplicate_active_jobs() -> None:
    duplicates = (
        op.get_bind()
        .execute(
            sa.text(
                f"""
                SELECT document_version_id FROM ingestion_jobs
                WHERE {ACTIVE_STATUSES}
                GROUP BY document_version_id HAVING count(*) > 1
                """
            )
        )
        .fetchall()
    )
    if duplicates:
        raise RuntimeError(
            f"{len(duplicates)} versions have multiple active jobs; "
            "reconcile them before running this migration"
        )


def downgrade() -> None:
    op.drop_index(
        "uq_ingestion_jobs_one_active_per_version", table_name="ingestion_jobs"
    )

    # Versions that reached "parsed" go back to "pending" so the old
    # constraint accepts them; their parsed artifact columns are kept.
    op.execute(
        "UPDATE document_versions SET processing_status = 'pending' "
        "WHERE processing_status = 'parsed'"
    )
    op.drop_constraint(
        "ck_version_processing_status", "document_versions", type_="check"
    )
    op.create_check_constraint(
        "ck_version_processing_status",
        "document_versions",
        "processing_status IN ('pending', 'processing', 'indexed', 'failed')",
    )

    op.drop_constraint("ck_job_target_stage", "ingestion_jobs", type_="check")
    op.drop_column("ingestion_jobs", "target_stage")
