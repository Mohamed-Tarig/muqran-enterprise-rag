import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.embeddings import EmbeddingError
from app.indexing.activation import refresh_active_version, sync_document_from_truth
from app.indexing.chunk_store import replace_chunks
from app.indexing.indexer import IndexedChunk, Indexer, VersionMetadata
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
    STAGE_INDEXED,
    STAGE_PARSED,
    PermanentProcessingError,
    has_reached,
)
from app.ingestion.processing import (
    DocumentProcessor,
    create_parser_registry,
)
from app.storage.artifacts.base import ArtifactStore
from app.storage.models import Document, DocumentVersion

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
    processing_status: str
    index_generation: str | None
    metadata: VersionMetadata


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
        indexer: Indexer | None = None,
        clock: Callable[[], datetime] | None = None,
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
        self.indexer = indexer
        self.clock = clock or (lambda: datetime.now(UTC))
        self._index_ready = False

    @property
    def supported_stages(self) -> tuple[str, ...]:
        if self.indexer is None:
            return (STAGE_PARSED,)
        return (STAGE_PARSED, STAGE_INDEXED)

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
            if target_stage not in self.supported_stages:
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

            # Phase 3b: index stage (chunk, embed, upsert to the vector index).
            # Runs outside any transaction; points are idempotent (fixed IDs).
            indexed: list[IndexedChunk] | None = None
            if target_stage == STAGE_INDEXED and not self._index_is_current(
                snapshot, reparsed=parsed is not None
            ):
                indexed = self._index(snapshot, parsed)

            # Phase 4: fenced finalization
            ownership_lost = False
            with Session(self.engine) as session, session.begin():
                job = get_owned_running_job(session, job_id, attempt_count)

                if job is None:
                    ownership_lost = True
                else:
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

                    if indexed is not None:
                        generation = self.indexer.generation
                        replace_chunks(
                            session,
                            version.id,
                            generation.chunker_name,
                            generation.chunker_version,
                            generation.chunker_params,
                            indexed,
                        )
                        version.processing_status = STAGE_INDEXED
                        version.chunk_count = len(indexed)
                        version.index_generation = generation.name
                        version.indexed_at = self.clock()

                    # Advance, never regress: a version already further along
                    # keeps its status.
                    if not has_reached(version.processing_status, STAGE_PARSED):
                        version.processing_status = STAGE_PARSED

                    if indexed is not None:
                        document = session.get(Document, version.document_id)
                        refresh_active_version(session, document, self.clock())

                    complete_job(session, job)

            if ownership_lost:
                logger.warning("Job %s ownership lost", job_id)
                # This attempt may have rewritten points with flags from an
                # outdated snapshot; re-project the committed state.
                if indexed is not None:
                    self._sync_activation(snapshot.metadata.document_id)
                return "ownership_lost"

            # Phase 5: make Qdrant reflect the committed activation. A failure
            # here leaves Qdrant stale (never over-permissive for new points);
            # reconcile_index repairs it.
            if indexed is not None:
                self._sync_activation(snapshot.metadata.document_id)

            logger.info(
                "Job %s completed (target=%s, parse=%s, index=%s)",
                job_id,
                target_stage,
                "ran" if parsed is not None else "checkpoint reused",
                f"{len(indexed)} chunks" if indexed is not None else "skipped",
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

            document = session.get(Document, version.document_id)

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
                processing_status=version.processing_status,
                index_generation=version.index_generation,
                metadata=VersionMetadata(
                    document_id=document.id,
                    version_id=version.id,
                    version_number=version.version_number,
                    external_id=document.external_id,
                    title=document.title,
                    department=document.department,
                    language=version.language,
                    document_type=document.document_type,
                    access_groups=list(document.access_groups),
                    effective_from=version.effective_from,
                    is_active=document.active_version_id == version.id,
                ),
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

    def _index_is_current(self, snapshot: _VersionSnapshot, reparsed: bool) -> bool:
        """True if the version is already indexed by this generation from the
        current parse output."""
        return (
            not reparsed
            and snapshot.processing_status == STAGE_INDEXED
            and snapshot.index_generation == self.indexer.generation.name
        )

    def _index(
        self, snapshot: _VersionSnapshot, parsed: ParsedDocument | None
    ) -> list[IndexedChunk]:
        if parsed is None:
            parsed = load_parsed_document(
                snapshot.parsed_artifact_uri, self.artifact_store
            )

        if not self._index_ready:
            self.indexer.ensure_ready()
            self._index_ready = True

        try:
            return self.indexer.index_version(snapshot.metadata, parsed)
        except EmbeddingError:
            raise  # embedding server down or slow: retry
        except ValueError as exc:
            # Deterministic: the same parse output yields no usable chunks.
            raise PermanentProcessingError(f"Indexing failed: {exc}") from exc

    def _sync_activation(self, document_id: UUID) -> None:
        try:
            sync_document_from_truth(
                self.engine, self.indexer.vector_index, document_id
            )
        except Exception:
            logger.exception(
                "Activation sync to vector index failed for document %s; "
                "run reconcile_index to repair",
                document_id,
            )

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
