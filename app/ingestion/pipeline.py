"""Ingestion pipeline stages and failure classification.

Two separate state machines are tracked (see docs/adr/007-ingestion-job-lifecycle.md):

* ``IngestionJob.status`` describes an *execution request*:
  pending -> running -> completed | retrying | failed.
* ``DocumentVersion.processing_status`` describes the *data*: the furthest
  pipeline stage the version has durably reached.

Every job pins the ``target_stage`` it must reach, so a job created today
(target ``parsed``) keeps the same meaning after indexing is added later.
"""

# Ordered pipeline stages. A version's processing_status is one of these
# (or "failed" when it never reached any stage).
STAGE_PENDING = "pending"
STAGE_PARSED = "parsed"
STAGE_INDEXED = "indexed"

STAGE_ORDER: tuple[str, ...] = (STAGE_PENDING, STAGE_PARSED, STAGE_INDEXED)

# Stages a job may target. "indexed" is reserved until chunking/indexing land.
SUPPORTED_TARGET_STAGES: tuple[str, ...] = (STAGE_PARSED,)

# The stage new jobs target. Raised to "indexed" when the index stage ships.
CURRENT_TARGET_STAGE = STAGE_PARSED

VERSION_FAILED = "failed"


def stage_rank(stage: str) -> int:
    """Position of a stage in the pipeline; "failed" ranks as not started."""
    if stage == VERSION_FAILED:
        return 0

    return STAGE_ORDER.index(stage)


def has_reached(current: str, target: str) -> bool:
    return stage_rank(current) >= stage_rank(target)


class PermanentProcessingError(Exception):
    """A failure that retrying the same pinned pipeline cannot fix.

    Examples: unsupported MIME type, corrupted or mismatched snapshot,
    a document with no extractable text (e.g. a scanned PDF without OCR).
    Transient failures (temporarily unavailable storage, database blips)
    must NOT use this class; they are retried up to ``max_attempts``.
    """
