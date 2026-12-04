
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

## Safe Worker Execution

```bash
uv run python -m scripts.run_worker --dry-run
```

Actual queue processing is deferred until the
document processing pipeline is implemented.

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

- Document processing currently validates raw content.
- Parsing, chunking, embeddings and indexing are pending.
- Retry backoff and worker heartbeats are not implemented.
- Fencing protects PostgreSQL job finalization only.
- External processing side effects are not fenced.
- Orphan artifact garbage collection is pending.
- Database connection failure recovery is pending.
- Production queue processing has not been executed.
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
