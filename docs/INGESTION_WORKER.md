
# Immutable Artifact Storage and Ingestion Worker

## Overview

The ingestion subsystem provides immutable document
snapshots, durable job tracking, concurrent job
claiming, retry management, and stale job recovery.

## Architecture

```mermaid
flowchart TD
    A[Source Connector] --> B[Registration Service]
    B --> C[Immutable Artifact Store]
    B --> D[(PostgreSQL)]
    D --> E[Job Claiming]
    E --> F[Ingestion Worker]
    C --> F
    F --> G[Content Integrity Verification]
    G --> H[Document Processing]
    H --> I[Job Finalization]
    I --> D
```

## Artifact Storage

- Abstract ArtifactStore interface.
- Local filesystem implementation.
- SHA-256 content-addressable storage.
- Atomic file publication using hard links.
- Content deduplication.
- Integrity verification during retrieval.
- Configurable artifact storage root.

## Existing Data Reconciliation

All 16 existing document versions were successfully
linked to their original content snapshots.

Recovery required exact SHA-256 hash matching.
No document, version, or ingestion job was deleted.

## Job Management

- PostgreSQL-backed durable job queue.
- SELECT FOR UPDATE SKIP LOCKED.
- Separate claim and finalization transactions.
- Configurable maximum attempts.
- Immediate retry on processing failure.
- Terminal failure after attempt exhaustion.
- Stale job recovery based on processing timeout.
- Attempt-based fencing for job finalization.

## Worker Configuration

| Setting | Default |
|---|---|
| Artifact root | data/artifacts |
| Job timeout | 300 seconds |
| Idle polling interval | 2 seconds |
| Maximum attempts | 3 |

## Staged Pipeline (Day 07)

See [ADR-007](adr/007-ingestion-job-lifecycle.md) for the full decision.

| Concept | Meaning |
|---|---|
| `ingestion_jobs.status` | Execution request: pending → running → completed / retrying / failed |
| `ingestion_jobs.target_stage` | Stage the job must reach, pinned at creation (`parsed` today) |
| `document_versions.processing_status` | Furthest stage the data reached: pending → parsed → indexed, or failed |

- Parse stage is skipped when a valid checkpoint exists (same parser name,
  parser version, normalization version, and a loadable parsed artifact).
- Checkpoint, status advance and job completion commit in one fenced transaction.
- Permanent failures (unsupported type, corrupted snapshot, unparseable
  content) fail on the first attempt; transient ones are retried.
- At most one active job per version (partial unique index).

## Operating the Worker

```bash
uv run python -m scripts.run_worker --dry-run   # configuration check only
uv run python -m scripts.run_worker --once      # process one job
uv run python -m scripts.run_worker             # continuous

# Enqueue versions below a stage (new stage rollout, reprocessing)
uv run python -m scripts.enqueue_backfill --target parsed [--include-failed]
```

## Real-Data Processing Run (Day 07)

The first real run processed the development queue on 2026-12-09:

| Metric | Result |
|---|---:|
| Jobs processed | 16 / 16 completed, 1 attempt each |
| Versions at `parsed` | 16 / 16 |
| Parsed blocks | 65 (32 headings, 33 paragraphs) |
| Extracted characters | ~5,100 |
| Backfill re-run | 0 candidates (idempotent) |

**Finding:** the synthetic corpus is very small (about 4 blocks per document).
It is enough to validate the pipeline, but not to evaluate chunking or
retrieval meaningfully. A larger corpus is a prerequisite for Days 10–20.

## Validation Results

| Test category | Passed |
|---|---:|
| Application and database integrity | 9 |
| Hashing and registration | 9 |
| Connectors and synchronization | 9 |
| Artifact storage and integration | 10 |
| Job claiming and lifecycle | 12 |
| Worker integration | 7 |
| Recovery and fencing | 9 |
| Total | 65 |

Execution time: 1.88 seconds.
Warnings: 0.

## Current Limitations

- Chunking, embeddings and indexing are pending.
- Retry backoff and worker heartbeats (lease renewal) are not implemented;
  a job running longer than the timeout is recovered while still running
  (fencing keeps this safe, but the work is wasted).
- Out-of-memory during parsing is retried, other parse errors are permanent.
- Fencing protects PostgreSQL job finalization only.
- External processing side effects are not fenced.
- Orphan artifact garbage collection is pending.
- Database connection failure recovery is pending.
- Filesystem crash durability is not fully guaranteed.
- Access control and source deletion synchronization
  remain pending.

## Deferred Technical Review

- Content-addressable storage.
- Atomic file operations and filesystem durability.
- Storage abstractions.
- Cross-store consistency.
- Transaction boundaries and row-level locking.
- Concurrent job claiming.
- At-least-once processing semantics.
- Retry strategies and failure classification.
- Stale job recovery and fencing tokens.
- Integration testing with committed transactions.
