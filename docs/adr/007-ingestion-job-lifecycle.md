# ADR-007 — Ingestion Job Lifecycle and Staged Pipeline

Status: Accepted | Day 07

## Context

The Day 06 worker marked an ingestion job `completed` after parsing, while the document version stayed `pending`. Once chunking and indexing are added, the meaning of "completed" would change, and versions that were already parsed would have no job left to move them forward unless someone edited database state by hand. Every parse failure was also retried, including failures that will happen again on every attempt, such as an unsupported format or a corrupted snapshot.

## Alternatives considered

1. **One job per stage** (parse job → chunk job → index job). Each stage scales and retries on its own, but the queue logic gets more complex, every stage needs a hand-off transaction, and partial pipelines are harder to reason about. That complexity isn't justified for a corpus of 200–500 documents.
2. **Keep one job open until the full pipeline exists.** No real documents could be processed until indexing ships, and parsing could not be validated end to end.
3. **One job per run, a target stage pinned on each job, and data status kept separate from job status (chosen).**

## Decision

- **Two state machines.** `ingestion_jobs.status` describes an *execution request*: `pending → running → completed | retrying | failed`. `document_versions.processing_status` describes the *data*: the furthest stage the version has durably reached (`pending → parsed → indexed`), or `failed` if it never reached any stage.
- **Pinned target.** Each job stores the `target_stage` it must reach. "Completed" therefore means the same thing for its whole life, across retries and across deployments. Existing jobs were migrated to `parsed`.
- **Idempotent stages with checkpoints.** A stage is skipped when a valid checkpoint exists. For parsing, that means the stored parser name, parser version and normalization version match the current ones, and the parsed artifact still loads.
- **Atomic, fenced finalization.** The stage checkpoint, the status advance and the job completion are committed in **one** transaction, and only by the worker that still owns the current attempt (fencing on `attempt_count`).
- **Status never regresses.** A failed re-run leaves the version at the stage it had already reached. The failure is recorded on the job.
- **Failure classification.** `PermanentProcessingError` covers failures that retrying cannot fix: an unsupported MIME type, a missing artifact URI, a hash mismatch or corrupted snapshot, a parse failure, or no extractable text. These fail on the first attempt. Other errors are treated as transient (for example, a missing file on possibly unmounted storage) and are retried up to `max_attempts`.
- **Backfill by data state.** `scripts/enqueue_backfill.py --target <stage>` enqueues jobs for versions below the target. This is how stages added later (indexing) and full reindexing (for example, a new embedding model) are rolled out. Failed versions are skipped unless `--include-failed` is given.
- **One active job per version.** A partial unique index on `document_version_id WHERE status IN ('pending','running','retrying')`. Backfill inserts with `ON CONFLICT DO NOTHING`, so concurrent or repeated runs are safe.

## Consequences and trade-offs

- Rolling out a new stage is two steps: deploy, then run the backfill. Nothing needs to be edited by hand.
- History stays honest. A job that completed with target `parsed` stays completed, and a new job carries the `indexed` target.
- Parse failures are assumed to be deterministic, because the input bytes are immutable and the parser version is pinned. Resource exhaustion (out of memory while parsing a huge PDF) would currently be classified as permanent. That is acceptable because `--include-failed` can re-queue it once limits are tuned.
- Still not covered: lease renewal (heartbeats), retry backoff, and fencing of external side effects such as future Qdrant writes. Qdrant writes will need attempt-scoped staging and a fenced publish step (see the Day 15 index lifecycle work).

## Validation

Integration tests cover checkpoint reuse, re-parsing after a parser version bump, atomic rollback of the checkpoint when finalization fails, stale-attempt fencing (including that no parse result is written), permanent versus transient failures, non-regression of a reached stage, backfill idempotency and filters, and database enforcement of the single-active-job rule.

This decision was reviewed by an independent AI reviewer (Codex). Its recommendations to pin the target per job, preserve progress on failure, and migrate before draining the queue were adopted.
