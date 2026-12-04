import logging

from sqlalchemy.orm import Session

from app.ingestion.hashing import compute_content_hash
from app.ingestion.jobs import (
    claim_next_job,
    complete_job,
    fail_job,
    get_owned_running_job,
    recover_stale_jobs,
)
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import DocumentVersion

logger = logging.getLogger(__name__)


class IngestionWorker:
    def __init__(
        self,
        engine,
        artifact_store: ArtifactStore,
        timeout_seconds: int = 300,
    ):
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")

        self.engine = engine
        self.artifact_store = artifact_store
        self.timeout_seconds = timeout_seconds

    def recover_stale_jobs(self) -> dict[str, int]:
        with Session(self.engine) as session, session.begin():
            stats = recover_stale_jobs(
                session,
                timeout_seconds=self.timeout_seconds,
            )

        if stats["recovered"]:
            logger.warning("Recovered stale jobs: %s", stats)

        return stats

    def process_next_job(self) -> str | None:

        # Phase 1: Claim the job
        with Session(self.engine) as session, session.begin():
            job = claim_next_job(session)

            if job is None:
                return None

            job_id = job.id
            version_id = job.document_version_id
            attempt_count = job.attempt_count

        # Phase 2: Load and validate the artifact
        try:
            with Session(self.engine) as session:
                version = session.get(DocumentVersion, version_id)

                if version is None:
                    raise ValueError("Document version not found")

                artifact_uri = version.artifact_uri
                expected_hash = version.content_hash

            if not artifact_uri:
                raise ValueError("Missing artifact URI")

            content = self.artifact_store.get(artifact_uri)

            if compute_content_hash(content) != expected_hash:
                raise ValueError("Document version hash mismatch")

            self.process_content(content)

        except Exception as exc:
            logger.exception("Job %s processing failed", job_id)

            with Session(self.engine) as session, session.begin():
                job = get_owned_running_job(
                    session,
                    job_id,
                    attempt_count,
                )

                if job is None:
                    logger.warning("Job %s ownership lost", job_id)
                    return "ownership_lost"

                return fail_job(
                    session,
                    job,
                    error_message=str(exc),
                )

        # Phase 3: Complete the owned job
        with Session(self.engine) as session, session.begin():
            job = get_owned_running_job(
                session,
                job_id,
                attempt_count,
            )

            if job is None:
                logger.warning("Job %s ownership lost", job_id)
                return "ownership_lost"

            complete_job(session, job)

        logger.info("Job %s completed", job_id)

        return "completed"

    def process_content(self, content: bytes) -> None:
        if not content:
            raise ValueError("Document content is empty")

        logger.info(
            "Validated document content: %s bytes",
            len(content),
        )
