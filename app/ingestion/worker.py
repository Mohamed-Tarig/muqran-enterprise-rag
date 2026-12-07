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
from app.ingestion.parsed_artifacts import persist_parsed_document
from app.ingestion.parsers.models import ParsedDocument
from app.ingestion.processing import (
    DocumentProcessor,
    create_parser_registry,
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
        processor: DocumentProcessor | None = None,
    ):
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")

        self.engine = engine
        self.artifact_store = artifact_store
        self.timeout_seconds = timeout_seconds

        self.processor = (
            processor
            if processor is not None
            else DocumentProcessor(create_parser_registry())
        )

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

        # Phase 1: Claim job
        with Session(self.engine) as session, session.begin():
            job = claim_next_job(session)

            if job is None:
                return None

            job_id = job.id
            version_id = job.document_version_id
            attempt_count = job.attempt_count

        try:
            # Phase 2: Load version metadata
            with Session(self.engine) as session:
                version = session.get(DocumentVersion, version_id)

                if version is None:
                    raise ValueError("Document version not found")

                artifact_uri = version.artifact_uri
                expected_hash = version.content_hash
                mime_type = version.mime_type
                language = version.language

            # Phase 3: Validate raw content
            if not artifact_uri:
                raise ValueError("Missing artifact URI")

            content = self.artifact_store.get(artifact_uri)

            if compute_content_hash(content) != expected_hash:
                raise ValueError("Document version hash mismatch")

            # Phase 4: Parse and normalize
            parsed = self.process_content(
                content,
                mime_type,
                language,
            )

            # Phase 5: Persist results and finalize
            with Session(self.engine) as session, session.begin():
                job = get_owned_running_job(
                    session,
                    job_id,
                    attempt_count,
                )

                if job is None:
                    logger.warning("Job %s ownership lost", job_id)
                    return "ownership_lost"

                version = session.get(DocumentVersion, version_id)

                if version is None:
                    raise ValueError("Document version not found")

                persist_parsed_document(
                    session=session,
                    version=version,
                    document=parsed,
                    artifact_store=self.artifact_store,
                )

                complete_job(session, job)

            logger.info("Job %s completed", job_id)

            return "completed"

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

    def process_content(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:

        return self.processor.process(
            content=content,
            mime_type=mime_type,
            language=language,
        )
