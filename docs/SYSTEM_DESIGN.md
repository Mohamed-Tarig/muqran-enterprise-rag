# Muqran Knowledge Hub — System Design

Version: 1.0 | Status: Accepted logical design | Day 02

## Context and boundaries

Muqran Technologies is a fictional 500-person technology and consulting company. The assistant provides bilingual, cited, permission-aware knowledge access. It does not execute business transactions or replace enterprise source systems. See [project scope](PROJECT_SCOPE.md) for requirements and provisional quality and performance targets.

```mermaid
flowchart LR
 E[Employees and managers] --> H[Muqran Knowledge Hub]
 A[Knowledge administrators] --> H
 H -->|Read knowledge and metadata| S[Enterprise knowledge sources]
 S -->|Change notifications| H
 H -->|Metrics and evaluation| M[AI engineer]
```

## Logical architecture

```mermaid
flowchart TD
 U[Users] --> API[Modular application API]
 S[Knowledge sources] --> C[Source connector]
 API -->|Knowledge management| Q[Durable job queue]
 C --> Q
 Q --> W[Independent ingestion worker]
 API --> R[Authorized query pipeline]
 W --> D[(Relational state store)]
 W --> I[(Search index)]
 W --> F[Artifact storage]
 W --> M[Model runtime]
 R --> D
 R --> I
 R --> M
 R --> API
```

The application contains logical modules for authentication, authorization, knowledge management, retrieval, reranking, context assembly, generation and response validation. Ingestion runs separately. Model serving is a separate runtime boundary; its concrete process layout remains undecided. Evaluation, testing, security and observability apply across both paths.

## Write path

1. Receive a source change notification or authorized management request; periodically reconcile source state to detect missed updates.
2. Resolve source identity, document version, metadata and change status. Persist a durable job before acknowledging acceptance; return a job ID for management requests.
3. Worker retrieves the intended source revision, validates it, parses text and tables, normalizes content, creates chunks and embeddings.
4. Store versioned intermediate artifacts and stage searchable records. Staged versions are not eligible for queries.
5. Verify completeness and search visibility, then atomically change the active-version pointer in the relational store, subject to source validity and ordering checks.
6. Retire obsolete index records according to retention rules. On failure, retry within limits and record failure; retain the previous version only while valid and authorized.

Deletion and permission revocation must remove eligibility even if cleanup is delayed. Duplicate or out-of-order events must not reactivate obsolete versions. Exact source event and queue protocols remain implementation decisions.

### Logical data contracts

| Stage | Input | Output |
|---|---|---|
| Parsing | Raw document revision | Structured content with source locations |
| Normalization | Structured content | Normalized content with provenance |
| Chunking | Normalized content | Identified chunks with source references |
| Embedding | Chunks | Model-versioned vectors |
| Indexing | Chunks, vectors, metadata | Staged searchable records |

## Read path

```mermaid
flowchart TD
 U[Question and authenticated identity] --> A[Resolve permissions and eligible versions]
 A --> B[Query understanding]
 B --> C[Pre-filtered hybrid retrieval]
 C --> D[Reranking]
 D --> E[Recheck evidence authorization and version]
 E --> F[Context assembly]
 F --> G[Grounded generation]
 G --> H[Response and citation validation]
 H --> I[Answer with sources or abstention]
```

Authorization is enforced server-side, not by the LLM. Apply eligibility restrictions to both lexical and vector retrieval. Recheck evidence before model exposure and ensure revocations are respected before release; exact concurrency semantics remain to be designed. Treat retrieved text as untrusted data. If authoritative eligibility cannot be established, fail closed. Response validation checks evidence references and support; it does not guarantee factual correctness.

## Storage and ownership

| Data | Authority or owner |
|---|---|
| Original knowledge | Enterprise source |
| Users, permissions, active versions and processing state | Relational store in current scope |
| Chunks, dense and sparse search representations | Rebuildable search index |
| Parsed and normalized content and processing artifacts | Artifact storage |

Use stable document IDs, version IDs, source URI, source modification time, indexing time, effective dates, status and content hashes. Preserve provenance, model revisions and processing configurations. Derived content inherits source access and retention restrictions. Local filesystem artifact storage is acceptable initially; specific products are not selected.

## Deployment and operational constraints

A containerized modular application, independent ingestion worker, durable queue, model runtime and storage boundaries. Logical boundaries need not correspond one-to-one to containers. Bound concurrency and queues to avoid ingestion starving interactive requests on the 12 GB VRAM / 16 GB RAM development machine. Measure resource contention and freshness lag. Production capacity is a target, not a demonstrated result.

## Verification plan

Test duplicate and out-of-order notifications, missed-event reconciliation, worker restart and bounded retry, failed staging, activation visibility, deletion and revocation, permission-filtered retrieval, bilingual grounding and citation accuracy. Measure retrieval and generation separately and record latency, failures and resource use. The project scope remains the reference for numerical targets; no benchmark results are claimed here.

## Accepted decisions

- [ADR-001 — Knowledge synchronization](adr/001-knowledge-synchronization.md)
- [ADR-002 — Ingestion execution](adr/002-ingestion-execution.md)
- [ADR-003 — Artifact persistence](adr/003-artifact-persistence.md)
- [ADR-004 — Retrieval authorization](adr/004-retrieval-authorization.md)
- [ADR-005 — Storage strategy](adr/005-storage-strategy.md)
- [ADR-006 — Deployment architecture](adr/006-deployment-architecture.md)

## Open implementation decisions

Technology stack, source connector implementation, queue durability mechanism, data schemas, active-version filter implementation, revocation race handling, model selection, resource limits, retention periods and freshness targets. Resolve these incrementally through implementation and measurement. External enterprise integrations and Azure remain optional as agreed in the scope.
