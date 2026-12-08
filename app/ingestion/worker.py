import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.ingestion.hashing import compute_content_hash
from app.ingestion.jobs import (
    claim_next_job,
    complete_job,
    fail_job,
    get_owned_running_job,
    recover_stale_jobs,
)
from app.ingestion.normalization import NORMALIZATION_VERSION
from app.ingestion.parsed_artifacts import (
    load_parsed_document,
    persist_parsed_document,
)
from app.ingestion.parsers.models import ParsedDocument
from app.ingestion.parsers.registry import UnsupportedDocumentTypeError
from app.ingestion.pipeline import (
    STAGE_PARSED,
    SUPPORTED_TARGET_STAGES,
    PermanentProcessingError,
    has_reached,
)
from app.ingestion.processing import (
    DocumentProcessor,
    create_parser_registry,
)
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import DocumentVersion

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _VersionSnapshot:
    """Plain copy of the version row, safe to use outside a session."""

    id: UUID
    artifact_uri: str | None
    content_hash: str
    mime_type: str
    language: str | None
    parsed_artifact_uri: str | None
    parser_name: str | None
    parser_version: str | None
    normalization_version: str | None


class IngestionWorker:
    """Runs one ingestion job at a time through the staged pipeline.

    Transaction layout (see docs/INGESTION_WORKER.md):

    1. Claim: short transaction, ``FOR UPDATE SKIP LOCKED``.
    2. Work: no transaction held while reading artifacts or parsing.
    3. Finalize: one fenced transaction persists the stage checkpoint,
       advances the version status and completes the job, atomically.
    """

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
        # Phase 1: claim
        with Session(self.engine) as session, session.begin():
            job = claim_next_job(session)

            if job is None:
                return None

            job_id = job.id
            version_id = job.document_version_id
            attempt_count = job.attempt_count
            target_stage = job.target_stage

        try:
            if target_stage not in SUPPORTED_TARGET_STAGES:
                raise PermanentProcessingError(
                    f"Target stage '{target_stage}' is not supported by this worker"
                )

            # Phase 2: load version metadata
            snapshot = self._load_version(version_id)

            # Phase 3: parse stage (skipped when a valid checkpoint exists)
            parsed = None
            if not self._parse_checkpoint_is_valid(snapshot):
                content = self._load_raw_content(snapshot)
                parsed = self._parse(content, snapshot)

            # Phase 4: fenced finalization
            with Session(self.engine) as session, session.begin():
                job = get_owned_running_job(session, job_id, attempt_count)

                if job is None:
                    logger.warning("Job %s ownership lost", job_id)
                    return "ownership_lost"

                version = session.get(DocumentVersion, version_id)

                if version is None:
                    raise ValueError("Document version not found")

                if parsed is not None:
                    persist_parsed_document(
                        session=session,
                        version=version,
                        document=parsed,
                        artifact_store=self.artifact_store,
                    )

                # Advance, never regress: a version already further along
                # (e.g. "indexed" in the future) keeps its status.
                if not has_reached(version.processing_status, STAGE_PARSED):
                    version.processing_status = STAGE_PARSED

                complete_job(session, job)

            logger.info(
                "Job %s completed (target=%s, parse=%s)",
                job_id,
                target_stage,
                "ran" if parsed is not None else "checkpoint reused",
            )

            return "completed"

        except Exception as exc:
            permanent = isinstance(exc, PermanentProcessingError)

            if permanent:
                logger.error("Job %s failed permanently: %s", job_id, exc)
            else:
                logger.exception("Job %s processing failed", job_id)

            with Session(self.engine) as session, session.begin():
                job = get_owned_running_job(session, job_id, attempt_count)

                if job is None:
                    logger.warning("Job %s ownership lost", job_id)
                    return "ownership_lost"

                return fail_job(
                    session,
                    job,
                    error_message=f"{type(exc).__name__}: {exc}",
                    permanent=permanent,
                )

    def _load_version(self, version_id: UUID) -> _VersionSnapshot:
        with Session(self.engine) as session:
            version = session.get(DocumentVersion, version_id)

            if version is None:
                raise PermanentProcessingError("Document version not found")

            return _VersionSnapshot(
                id=version.id,
                artifact_uri=version.artifact_uri,
                content_hash=version.content_hash,
                mime_type=version.mime_type,
                language=version.language,
                parsed_artifact_uri=version.parsed_artifact_uri,
                parser_name=version.parser_name,
                parser_version=version.parser_version,
                normalization_version=version.normalization_version,
            )

    def _load_raw_content(self, snapshot: _VersionSnapshot) -> bytes:
        if not snapshot.artifact_uri:
            raise PermanentProcessingError("Missing artifact URI")

        try:
            content = self.artifact_store.get(snapshot.artifact_uri)
        except FileNotFoundError:
            # Possibly transient (e.g. shared storage not mounted yet): retry.
            raise
        except ValueError as exc:
            # Invalid URI or stored bytes no longer match their hash.
            raise PermanentProcessingError(f"Raw artifact unusable: {exc}") from exc

        if compute_content_hash(content) != snapshot.content_hash:
            raise PermanentProcessingError("Document version hash mismatch")

        return content

    def _parse(self, content: bytes, snapshot: _VersionSnapshot) -> ParsedDocument:
        # Parsing is a deterministic function of immutable bytes and a pinned
        # parser version, so a parse failure will repeat on every retry.
        try:
            return self.process_content(
                content,
                snapshot.mime_type,
                snapshot.language,
            )
        except UnsupportedDocumentTypeError as exc:
            raise PermanentProcessingError(str(exc)) from exc
        except MemoryError:
            # Resource exhaustion may not repeat on another worker: retry.
            raise
        except Exception as exc:
            # e.g. zipfile.BadZipFile (DOCX), pymupdf.FileDataError (PDF).
            raise PermanentProcessingError(
                f"Parsing failed: {type(exc).__name__}: {exc}"
            ) from exc

    def _parse_checkpoint_is_valid(self, snapshot: _VersionSnapshot) -> bool:
        """True if a stored parse result can be reused instead of re-parsing.

        Reuse requires the same parser implementation, parser version and
        normalization version, and an artifact that still loads cleanly.
        """
        if not snapshot.parsed_artifact_uri:
            return False

        try:
            parser = self.processor.registry.get_parser(snapshot.mime_type)
        except UnsupportedDocumentTypeError:
            return False

        if (
            snapshot.parser_name != parser.name
            or snapshot.parser_version != parser.version
            or snapshot.normalization_version != NORMALIZATION_VERSION
        ):
            return False

        try:
            load_parsed_document(snapshot.parsed_artifact_uri, self.artifact_store)
        except (OSError, ValueError):  # missing file, bad hash, invalid JSON
            logger.warning(
                "Parsed checkpoint for version %s is unreadable; re-parsing",
                snapshot.id,
            )
            return False

        return True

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
