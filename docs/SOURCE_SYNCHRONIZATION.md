
# Enterprise Source Synchronization

## Overview

The synchronization pipeline discovers enterprise
documents, retrieves their content, detects changes,
and registers document versions and ingestion jobs
in PostgreSQL.

## Architecture

```mermaid
flowchart TD
    A[Enterprise Knowledge Sources] --> B[Source Connector]
    B --> C[Synchronization Service]
    C --> D[Content Hashing]
    D --> E[Registration Service]
    E --> F[(PostgreSQL)]
    F --> G[Pending Ingestion Jobs]
```

## Implemented Components

- SourceDocument data contract
- Abstract SourceConnector interface
- FilesystemConnector
- Manifest-based document discovery
- SHA-256 content hashing
- Document registration service
- Source synchronization service
- Synchronization CLI

## Engineering Decisions

- Connector-independent synchronization logic.
- Source-scoped document identity.
- Content-based change detection.
- Idempotent sequential synchronization.
- Automatic document version creation.
- Transactional document and job registration.
- Independent transaction per knowledge source.
- Deferred activation until indexing succeeds.
- Basic filesystem path traversal protection.

## Knowledge Dataset

Synthetic enterprise knowledge for Muqran Technologies.

| Department | Documents |
|---|---:|
| HR | 5 |
| IT | 5 |
| Operations | 5 |
| Total | 15 |

The initial dataset uses Arabic and English
Markdown documents with source manifests.

## Validation Results

| Metric | Result |
|---|---:|
| Knowledge sources | 3 |
| Registered documents | 15 |
| Document versions | 16 |
| Ingestion jobs | 16 |
| Automated tests | 27/27 |
| Execution time | 1.13s |
| Warnings | 0 |

## Current Limitations

- Immutable raw artifact storage is not implemented.
- Access groups are not persisted or enforced.
- Source deletion detection is not implemented.
- Concurrent first-time registration needs handling.
- Version-level metadata changes need handling.
- Document-level failure recovery is not implemented.
- Source manifests require consistent metadata updates.
- Ingestion workers and vector indexing are pending.

## Deferred Technical Review

- Dependency inversion and abstract interfaces.
- Pydantic data contracts.
- Content hashing and idempotency.
- Transaction boundaries.
- Row-level locking and concurrency.
- Fake connectors and test isolation.
- Synchronization and versioning trade-offs.
