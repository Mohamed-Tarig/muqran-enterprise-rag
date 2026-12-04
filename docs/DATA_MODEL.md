
# Enterprise Knowledge Data Model

## Overview

PostgreSQL serves as the authoritative store for
document identity, version state, and ingestion jobs.

## Entity Relationships

```mermaid
erDiagram
    KNOWLEDGE_SOURCES ||--o{ DOCUMENTS : contains
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : has
    DOCUMENT_VERSIONS ||--o{ INGESTION_JOBS : processes
    DOCUMENTS o|--o| DOCUMENT_VERSIONS : activates
```

## Design Decisions

- UUID-based internal identifiers.
- Stable external document identifiers.
- Source-scoped document uniqueness.
- Content hashes for future change detection.
- Separate document identity and version state.
- Authoritative active-version pointer.
- Composite foreign key for version ownership.
- Soft deletion support.
- Separate ingestion job tracking.
- Database-level integrity constraints.

## Database Migrations

- Migration tool: Alembic
- Initial revision: f024ce3df0b7
- Circular foreign key handled explicitly
  through migration operations.

## Validation Results

| Check | Result |
|---|---|
| Valid document registration | PASS |
| Duplicate document prevention | PASS |
| Duplicate version prevention | PASS |
| Active version ownership | PASS |
| Invalid processing status rejection | PASS |
| Retry limit enforcement | PASS |
| Alembic schema consistency check | PASS |

Total automated tests: 9 passed in 0.75s.
Warnings: 0.

## Current Limitations

- Access control models are not implemented yet.
- Version activation workflow is not implemented.
- Source synchronization is not implemented.
- Ingestion workers are not implemented.
- Migration downgrade has not been tested.

## Deferred Review

- SQLAlchemy typed declarative mapping.
- Database constraints and composite keys.
- Alembic migration lifecycle.
- Pytest fixtures and test isolation.
- Transaction management and rollback.
- Flush vs. commit.
- Database integrity test implementation.
