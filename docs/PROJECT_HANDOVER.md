# Muqran Enterprise RAG — 30-Day Learning Plan & Technical Handover

**Handover date:** December 7, 2026  
**Target roles:** AI Engineer / LLM Engineer  
**Project:** Muqran Knowledge Hub — Bilingual Enterprise Knowledge Assistant  
**Repository:** [Mohamed-Tarig/muqran-enterprise-rag](https://github.com/Mohamed-Tarig/muqran-enterprise-rag)  
**Current milestone:** Day 07 — Step 15: Processing & Worker Integration Tests

## Executive summary

The project was initiated as a 30-day intensive engineering program to improve technical interview readiness through building a realistic, production-oriented Enterprise RAG system.

The learner entered the program with previous practical experience in RAG, embeddings, Qdrant, reranking, AI agents, MCP, local LLM inference, quantization, benchmarking, and a recently reported successful Azure AI-103 certification.

The objective was not to build another basic chatbot, but to understand how enterprise knowledge systems are designed, implemented, tested, deployed, evaluated, and maintained.

The first six project days have been completed. Day 07 is in progress. Most of the implementation so far has focused on data ingestion, backend infrastructure, document lifecycle management, asynchronous processing, reliability, and document extraction.

**The main concern is the growing gap between implementation progress and independently demonstrated understanding.** Much of the code was provided by the mentor, implemented by the learner, and validated through automated tests. Several conceptual discussions, practical exercises, and interview questions were deliberately postponed.

The system is therefore more advanced in implementation than the learner's demonstrated ability to independently explain, design, and reproduce all its components.

---

# 1. The full 30-day plan

## 1.1 Original project objectives

The agreed project is a bilingual Arabic/English enterprise knowledge assistant for a fictional Saudi technology company, Muqran Technologies.

The planned product should support:

- Multiple enterprise knowledge sources and document formats.
- Frequently updated corporate knowledge.
- Document versioning and automated synchronization.
- Permission-aware knowledge retrieval.
- Hybrid search and reranking.
- Grounded LLM responses with citations.
- Abstention when sufficient evidence is unavailable.
- Quantitative evaluation of retrieval and answer quality.
- System monitoring, testing, deployment, and operational reliability.
- Open-source implementation first, followed by Azure integration.

The original plan established these objectives and an incremental engineering approach. However, a complete, frozen day-by-day syllabus for all 30 days was not established in the conversation record available to me.

Consequently, **Days 01–07 below reflect the actual learning sequence; Days 08–30 are a proposed continuation reconstructed from the agreed project scope**, rather than a claim that every daily milestone was previously approved.

## 1.2 Days 01–07: Actual learning sequence

| Day | Topic | Deliverable | Status |
|---|---|---|---|
| 01 | Requirements engineering | Project scope, enterprise use cases, functional and non-functional requirements, quality targets | Completed |
| 02 | System design and architecture | Architecture documentation and six Architecture Decision Records | Completed |
| 03 | Engineering foundation | Python environment, Docker infrastructure, FastAPI, PostgreSQL, Qdrant, health checks and tests | Completed |
| 04 | Enterprise data modeling | Relational models, database constraints, Alembic migrations and integration tests | Completed |
| 05 | Knowledge dataset and source connectors | Synthetic dataset, connector abstraction, synchronization, hashing and document versioning | Completed |
| 06 | Artifact storage and ingestion worker | Immutable content storage, job claiming, retries, stale-job recovery and fencing | Completed |
| 07 | Document parsing and normalization | Markdown/PDF/DOCX parsers, structured document representation, normalization, parsed artifact persistence and worker integration | In progress |

## 1.3 Days 08–30: Proposed continuation

This continuation incorporates the recently recommended technical review checkpoint before progressing further.

| Day | Topic | Target deliverable |
|---|---|---|
| 08 | Technical review I | Explain requirements, architecture, data modeling and synchronization independently |
| 09 | Technical review II | Explain worker reliability, document processing, testing and Azure equivalents; complete mock interview |
| 10 | Chunking strategies | Fixed-size, recursive and structure-aware chunking implementations |
| 11 | Chunking evaluation | Comparative experiments on chunk size, overlap, Arabic text and table preservation |
| 12 | Embedding models | Embedding interface and multilingual model selection |
| 13 | Embedding benchmarking | Compare retrieval quality, latency, memory consumption and model trade-offs |
| 14 | Vector indexing | Qdrant schema, payload metadata, deterministic point identifiers and index upserts |
| 15 | Index lifecycle management | Version activation, safe index updates, reindexing and cross-store consistency |
| 16 | Enterprise access control | User/group representation, document permissions and authorized retrieval |
| 17 | Dense retrieval | Semantic search pipeline with metadata filtering |
| 18 | Sparse and hybrid retrieval | Keyword/sparse retrieval, dense retrieval and fusion strategies |
| 19 | Reranking | Cross-encoder reranking and comparative retrieval experiments |
| 20 | Retrieval evaluation | Labeled bilingual dataset, Recall@K, MRR and retrieval error analysis |
| 21 | LLM integration | Local and API-based generation providers, inference configuration and benchmarking |
| 22 | Context engineering | Context assembly, prompt templates, token budgets and evidence selection |
| 23 | Grounding and citations | Source attribution, citation validation, abstention and conflicting evidence handling |
| 24 | RAG security | Permission leakage tests, indirect prompt injection defense and safe document handling |
| 25 | End-to-end RAG evaluation | Correctness, faithfulness, citation accuracy and abstention benchmarks |
| 26 | Observability | Structured logs, request tracing, latency and resource metrics |
| 27 | Performance and optimization | Load testing, concurrency, caching, throughput and bottleneck analysis |
| 28 | Product interface and deployment | Employee assistant interface, basic administration dashboard and containerized deployment |
| 29 | Azure architecture mapping | Managed-service equivalents and a focused Azure integration proof of concept |
| 30 | Final delivery and interview | Architecture walkthrough, measured results, GitHub portfolio documentation and mock technical interview |

This continuation is ambitious. Completing every feature to genuine production standards within 30 days is unlikely, particularly on the current hardware. The next mentor should prioritize a complete, measurable RAG vertical slice over implementing every advanced feature.

## 1.4 Previously agreed acceptance targets

These were design targets, not achieved results.

| Metric | Target |
|---|---:|
| Retrieval Recall@5 | ≥ 90% |
| Answer correctness | ≥ 85% |
| Faithfulness | ≥ 95% |
| Citation accuracy | ≥ 95% |
| Abstention accuracy | ≥ 90% |
| P95 retrieval latency | ≤ 1 second |
| Time to first token | ≤ 3 seconds |
| End-to-end response latency | ≤ 15 seconds |
| Unauthorized information leakage | Zero observed in security tests |

The fictional deployment scenario was approximately 500 employees, 200 daily active users, 1,000 daily requests, 10 peak concurrent requests, and an initial target of 200–500 documents.

None of these scale or RAG quality targets have been validated yet.

---

# 2. Progress: What Was Actually Completed

## Day 01 — Requirements Engineering

**Status: Completed**

Deliverable: `docs/PROJECT_SCOPE.md`

Completed work:

- Defined the fictional enterprise and its operating environment.
- Identified HR, IT and Operations as initial knowledge domains.
- Established functional and non-functional requirements.
- Defined quality and performance acceptance criteria.
- Identified use cases involving direct questions, cross-language retrieval, multiple documents, conflicting policies, outdated information and restricted knowledge.
- Distinguished knowledge retrieval from transactional API access and agent-based actions.
- Established the project as a read-only enterprise knowledge assistant for its initial scope.

The scope also established that daily completion should include a concrete deliverable, validation evidence, documentation, a Git commit and interview questions.

**Learning assessment:** The learner participated in requirements discussions and answered scenario-based questions. Understanding of RAG applicability was demonstrated, although the reasoning was not always sufficiently detailed for a technical interview.

## Day 02 — System Design & Architecture

**Status: Completed — technical review deferred**

Deliverables:

- `docs/SYSTEM_DESIGN.md`
- Six Architecture Decision Records under `docs/adr/`

Completed architecture decisions:

| ADR | Subject |
|---|---|
| ADR-001 | Event-driven knowledge synchronization and reconciliation |
| ADR-002 | Asynchronous ingestion workers and durable job processing |
| ADR-003 | Persistence of document processing artifacts |
| ADR-004 | Permission-aware retrieval using pre-filtering |
| ADR-005 | Specialized storage and data ownership |
| ADR-006 | Modular monolith with independent worker and model runtime |

The learner contributed to the architectural discussions and selected several approaches. However, detailed independent justification of some decisions was postponed.

Deferred interview questions:

- Why should ingestion and query processing be separated?
- How can consistency be maintained across PostgreSQL and Qdrant?
- Why choose a modular monolith instead of microservices?

## Day 03 — Engineering Foundation

**Status: Completed**

Deliverable: `docs/ENGINEERING_BASELINE.md`

Implemented:

- Python project and virtual environment using `uv`.
- Dependency management using `pyproject.toml` and `uv.lock`.
- FastAPI application.
- PostgreSQL and Qdrant containers using Docker Compose.
- Environment-based configuration using Pydantic Settings.
- PostgreSQL connection pooling.
- Qdrant client and connectivity checks.
- Application health and dependency readiness endpoints.
- Ruff linting and formatting.
- Initial automated tests.

Practical validation included stopping Qdrant, observing a readiness failure, restarting it, and confirming recovery.

PostgreSQL and Qdrant together consumed approximately 85 MiB of memory in one idle-state observation. This was not a load test.

**Confirmed automated tests:** 3 passed.

**Deferred exercise:** Independently implement a PostgreSQL readiness failure test and explain the difference between mocking and integration testing.

## Day 04 — Enterprise Data Modeling

**Status: Completed**

Deliverable: `docs/DATA_MODEL.md`

Implemented four relational models:

| Table | Responsibility |
|---|---|
| `knowledge_sources` | Registered enterprise knowledge sources |
| `documents` | Stable document identities and active-version references |
| `document_versions` | Version history, content hashes and processing metadata |
| `ingestion_jobs` | Durable processing jobs, status and retry tracking |

Implemented database-level constraints for:

- Source-scoped document uniqueness.
- Unique document version numbers.
- Valid processing statuses.
- Retry limits.
- Active-version ownership using a composite foreign key.

Alembic was initialized and the initial schema migration was applied.

A separate `muqran_test` database was created for integration testing. Transaction-based test isolation was implemented using a Pytest fixture.

Five SQLAlchemy transaction rollback warnings were encountered and resolved.

**Confirmed automated tests:** 9 passed, zero warnings.

**Additional validation:** Alembic reported no new upgrade operations.

**Not completed:** Access-control tables, version activation logic and practical migration downgrade testing.

## Day 05 — Enterprise Dataset & Source Synchronization

**Status: Completed**

Deliverable: `docs/SOURCE_SYNCHRONIZATION.md`

Created a synthetic enterprise dataset containing 15 documents and three source manifests:

| Knowledge source | Documents |
|---|---:|
| Corporate / HR | 5 |
| IT | 5 |
| Operations | 5 |
| **Total** | **15** |

The dataset contains Arabic and English corporate policies and procedures.

Implemented:

- `SourceDocument` metadata contract.
- Abstract `SourceConnector` interface.
- `FilesystemConnector`.
- Manifest-based document discovery.
- Basic filesystem path traversal protection.
- SHA-256 content hashing.
- Document registration service.
- Document version creation.
- Source synchronization service.
- Synchronization CLI.
- Sequential idempotency and change detection.

Actual synchronization created three knowledge sources, 15 documents, 15 document versions and 15 jobs.

A real source document, `HR-GDE-001 — Onboarding Guide`, was modified to validate change detection. The system created Version 2 while preserving Version 1.

Verified database state after the update:

| Entity | Count |
|---|---:|
| Knowledge sources | 3 |
| Documents | 15 |
| Document versions | 16 |
| Ingestion jobs | 16 |

**Confirmed automated tests:** 27 passed, zero warnings.

**Not completed:** Real SharePoint or Confluence connectors, event-driven synchronization, source deletion detection, permission enforcement and concurrent first-time document registration.

## Day 06 — Immutable Artifact Storage & Ingestion Worker

**Status: Completed — within the defined prototype scope**

Deliverable: `docs/INGESTION_WORKER.md`

Implemented:

- Abstract `ArtifactStore` interface.
- Local content-addressable artifact storage.
- SHA-256-based storage identifiers.
- Atomic file publication using hard links.
- Deduplication.
- Integrity verification during retrieval.
- Concurrent artifact-write testing.
- Integration of artifact storage with document registration.
- Existing-data reconciliation.
- PostgreSQL job claiming using `FOR UPDATE SKIP LOCKED`.
- Job lifecycle management.
- Retry handling and terminal failure.
- Ingestion worker.
- Stale-job recovery.
- Attempt-based fencing.
- Worker CLI with dry-run, single-job and continuous execution options.

All 16 existing document versions were reconciled with their correct original content.

The original version of the modified onboarding document was recovered from its backup after verifying the recorded SHA-256 hash.

Verified reconciliation results:

| Metric | Result |
|---|---:|
| Versions | 16 |
| Linked artifacts | 16 |
| Missing artifacts | 0 |
| Matching artifact references | 16 |
| Unrecoverable versions | 0 |

A second reconciliation run verified the existing artifacts without creating additional links.

**Confirmed automated tests:** 65 passed in 1.88 seconds.

**Important limitation:** The worker was only executed against test data. Its CLI was successfully initialized in dry-run mode against the development environment. The real queue was intentionally not processed because the worker initially performed content validation only.

## Day 07 — Document Parsing & Normalization

**Status: In progress**

Implemented:

- Structured document representation using Pydantic.
- Document block types and metadata.
- Abstract document parser interface.
- MIME-type-based parser registry.
- Markdown parser using `markdown-it-py`.
- PDF parser using PyMuPDF.
- DOCX parser using `python-docx`.
- Arabic and English text normalization.
- Parsed document JSON serialization.
- Parsed artifact persistence.
- Processing metadata fields in PostgreSQL.
- Database migration for parsed artifacts.
- Document processing service.
- Integration of parsing and normalization into the ingestion worker.
- Ownership checks before saving processing results.

Successful practical demonstrations included:

- Parsing the real onboarding document into five structured blocks.
- Preserving heading hierarchy and section paths.
- Extracting text from synthetic PDF documents with page references.
- Extracting DOCX paragraphs, headings, lists and tables.
- Normalizing English and Arabic whitespace.
- Preserving Arabic letters, diacritics and numerical representations.
- Removing selected invisible formatting characters.
- Preserving code-block indentation.
- Round-trip serialization and restoration of structured documents through automated tests.

The following migration was created and successfully applied:

```text
Revision: 9d3c9c1f6be9
Parent:   f024ce3df0b7
Purpose:  Add parsed artifact metadata to document versions
```

A missing `app/ingestion/processing.py` module caused a test collection failure during worker integration. The module was subsequently created, resolving the import error.

**Latest confirmed result:**

```text
115 passed in 2.87s
```

A further ten tests were provided in Step 15, targeting:

- Six document processor tests.
- Four worker persistence and atomicity tests.
- Additional assertions in the existing fencing test.

**Their execution has not been confirmed.** Therefore, 125 tests must not be reported as a completed milestone.

### Exact resume point

Resume at **Day 07 — Step 15**:

1. Confirm whether the ten additional tests have been added.
2. Execute the complete test suite and verify the expected 125 passing tests.
3. Verify that all real document versions have valid raw artifacts.
4. Process the 16 existing versions through the integrated parsing worker, with a clear plan for subsequent indexing.
5. Verify parsed artifacts and processing metadata.
6. Document limitations and commit Day 07.
7. Begin the technical review checkpoint.

Do not assume the real documents have already been processed or indexed.

## Overall progress

| Metric | Value |
|---|---:|
| Completed project days | 6 / 30 |
| Current day | 07 |
| Confirmed passing tests | 115 |
| Verified raw artifacts | 16 / 16 |

**Cumulative confirmed automated tests**

| Day | Passing tests |
|---|---:|
| 03 | 3 |
| 04 | 9 |
| 05 | 27 |
| 06 | 65 |
| 07 | 115 |

Six completed days represent 20% of the planned learning schedule. This does **not** establish that 20% of the engineering effort or production readiness has been completed.

---
# 3. Code and Project

## 3.1 Project identity

| Item | Details |
|---|---|
| Project name | Muqran Enterprise RAG |
| Product name | Muqran Knowledge Hub |
| Repository | `Mohamed-Tarig/muqran-enterprise-rag` |
| Main branch | `main` |
| Local project directory | `~/projects/muqran-enterprise-rag` |
| External knowledge directory | `~/projects/muqran-knowledge-sources` |
| Development approach | Open-source first |
| Architecture | Modular monolith with independent ingestion worker |
| Target languages | Arabic and English |

The Git working tree was confirmed clean and synchronized with `origin/main` at the end of Day 06. Day 07 changes have not been confirmed as committed and pushed.

## 3.2 Development hardware and environment

| Component | Specification |
|---|---|
| CPU | Intel Core i5-12400F |
| GPU | NVIDIA RTX 3060, 12 GB VRAM |
| RAM | 16 GB |
| Storage | 1 TB SSD |
| Host OS | Windows 11 |
| Development OS | WSL Ubuntu 24.04 |
| Python | 3.12.3 |
| Package manager | uv 0.13.12 |
| Docker | 29.9.3 |
| Docker Compose | 5.7.0 |
| IDE | Visual Studio Code |

The workstation is adequate for the current ingestion pipeline and reasonably sized local embedding and reranking models.

Future experiments involving large language models, long context windows and multiple simultaneous requests will need careful memory management. A RAM upgrade to 32 GB was previously considered but has not been confirmed.

## 3.3 Technology stack

| Category | Technology | Current status |
|---|---|---|
| Programming language | Python | Working |
| API framework | FastAPI | Basic endpoints working |
| ASGI server | Uvicorn | Working |
| Configuration | Pydantic Settings | Working |
| Data validation | Pydantic | Working |
| Relational database | PostgreSQL 17.6 | Working |
| ORM | SQLAlchemy | Working |
| Database driver | Psycopg | Working |
| Database migrations | Alembic | Working |
| Vector database | Qdrant 1.17.0 | Running; indexing not implemented |
| Container infrastructure | Docker Compose | Working |
| Testing | Pytest | Working |
| Linting and formatting | Ruff | Working |
| Content hashing | Python `hashlib`, SHA-256 | Working |
| Artifact storage | Local filesystem | Working |
| Job queue | PostgreSQL-backed queue | Working in integration tests |
| Markdown processing | markdown-it-py | Working |
| PDF processing | PyMuPDF | Basic extraction working |
| DOCX processing | python-docx | Basic structured extraction working |
| Embedding model | Not selected for this project | Not started |
| Reranking model | Not selected for this project | Not started |
| LLM provider | Not selected for this project | Not started |
| User interface | Conceptual mockup only | Not implemented |
| Azure integration | Planned | Not started |
| Monitoring | Basic Python logging | Partially working |

Previous experience with Ollama, Qwen models and local inference benchmarks exists outside this project. Those results should not be presented as Muqran-specific benchmarks.

## 3.4 Repository structure

The following structure reconstructs the files and modules created during our sessions. It is not a fresh filesystem or GitHub inventory, so incidental files may be missing.

```text
muqran-enterprise-rag/
│
├── app/
│   ├── api/
│   ├── core/
│   │   └── config.py
│   │
│   ├── ingestion/
│   │   ├── connectors/
│   │   │   ├── base.py
│   │   │   └── filesystem.py
│   │   │
│   │   ├── parsers/
│   │   │   ├── models.py
│   │   │   ├── base.py
│   │   │   ├── registry.py
│   │   │   ├── markdown.py
│   │   │   ├── pdf.py
│   │   │   └── docx.py
│   │   │
│   │   ├── hashing.py
│   │   ├── registration.py
│   │   ├── synchronization.py
│   │   ├── jobs.py
│   │   ├── worker.py
│   │   ├── normalization.py
│   │   ├── parsed_artifacts.py
│   │   └── processing.py
│   │
│   ├── retrieval/
│   │   └── [Package scaffold only]
│   │
│   ├── generation/
│   │   └── [Package scaffold only]
│   │
│   ├── storage/
│   │   ├── artifacts/
│   │   │   ├── base.py
│   │   │   └── local.py
│   │   │
│   │   ├── models/
│   │   │   ├── base.py
│   │   │   ├── knowledge_source.py
│   │   │   ├── document.py
│   │   │   ├── document_version.py
│   │   │   └── ingestion_job.py
│   │   │
│   │   ├── postgres.py
│   │   └── qdrant.py
│   │
│   └── main.py
│
├── scripts/
│   ├── sync_sources.py
│   ├── reconcile_artifacts.py
│   └── run_worker.py
│
├── migrations/
│   ├── env.py
│   └── versions/
│       ├── f024ce3df0b7_*.py
│       └── 9d3c9c1f6be9_*.py
│
├── tests/
│   ├── conftest.py
│   ├── test_health.py
│   ├── test_readiness.py
│   ├── test_document_models.py
│   ├── test_hashing.py
│   ├── test_registration.py
│   ├── test_filesystem_connector.py
│   ├── test_synchronization.py
│   ├── test_artifact_storage.py
│   ├── test_jobs.py
│   ├── test_worker.py
│   ├── test_markdown_parser.py
│   ├── test_parser_registry.py
│   ├── test_pdf_parser.py
│   ├── test_docx_parser.py
│   ├── test_normalization.py
│   ├── test_parsed_artifacts.py
│   └── test_processing.py
│       [Requested; creation and execution
│        not yet confirmed]
│
├── docs/
│   ├── PROJECT_SCOPE.md
│   ├── SYSTEM_DESIGN.md
│   ├── ENGINEERING_BASELINE.md
│   ├── DATA_MODEL.md
│   ├── SOURCE_SYNCHRONIZATION.md
│   ├── INGESTION_WORKER.md
│   └── adr/
│       └── [Six architecture decision records]
│
├── data/
│   └── artifacts/
│       [Local storage; excluded from Git]
│
├── compose.yaml
├── alembic.ini
├── pyproject.toml
├── uv.lock
├── .env
├── .env.example
├── .gitignore
└── README.md
```

The source dataset is deliberately maintained outside the application repository:

```text
muqran-knowledge-sources/
├── corporate/
│   ├── manifest.json
│   └── 5 Markdown documents
├── it/
│   ├── manifest.json
│   └── 5 Markdown documents
└── operations/
    ├── manifest.json
    └── 5 Markdown documents
```

A backup of the modified onboarding document was also created during versioning experiments.

## 3.5 Current architecture

### INGESTION PATH

| Component | Details | Status |
|---|---|---|
| External Enterprise Knowledge Sources | 15 synthetic documents across 3 sources | Working |
| Source Connectors & Synchronization | Discovery, metadata and content fetching | Working |
| Document Registration | SHA-256, identity, versioning and jobs | Working |
| PostgreSQL | Metadata & durable jobs | Working |
| Artifact Store | Immutable raw content | Working |
| Ingestion Worker | Claiming, retries, recovery and fencing | Working |
| Document Processing | Parsing and normalization | In progress |
| Parsed Artifact Persistence | Structured JSON and processing metadata | In progress |
| Chunking & Embedding Generation | Not started | Not started |
| Qdrant Vector Index | Infrastructure available; no implemented index pipeline | Not started |

```mermaid
flowchart TD
    A[External Enterprise Knowledge Sources] --> B[Source Connectors & Synchronization]
    B --> C[Document Registration]
    C --> D[(PostgreSQL)]
    C --> E[Artifact Store]
    D --> F[Ingestion Worker]
    E --> F
    F --> G[Document Processing]
    G --> H[Parsed Artifact Persistence]
    H --> I[Chunking & Embedding Generation]
    I --> J[Qdrant Vector Index]
```

### QUERY PATH — NOT IMPLEMENTED

```text
Employee Question & Identity
    ↓
Authorization and Active-version Filtering
    ↓
Hybrid Retrieval
    ↓
Reranking
    ↓
Context Assembly
    ↓
LLM Generation
    ↓
Grounded Answer & Citations
```

## 3.6 Database design

PostgreSQL acts as the authoritative store for the application's document identities, processing state and version references.

The original external knowledge sources remain the authority for the source documents themselves.

```mermaid
erDiagram
    knowledge_sources ||--o{ documents : contains
    documents ||--o{ document_versions : has
    document_versions ||--o{ ingestion_jobs : processes
    documents o|--o| document_versions : "active version reference"
    knowledge_sources {
        uuid id
        string name
        string source_type
        text base_uri
        boolean is_active
    }
    documents {
        uuid id
        uuid source_id
        string external_id
        uuid active_version_id
        string department
    }
    document_versions {
        uuid document_id
        int version_number
        string content_hash
        string processing_status
        text artifact_uri
        text parsed_artifact_uri
    }
    ingestion_jobs {
        uuid document_version_id
        string status
        int attempt_count
        int max_attempts
        datetime started_at
        datetime completed_at
    }
```

Simplified relational model; not every column or constraint is shown.

## 3.7 Current system functionality

| Capability | Status |
|---|---|
| Start infrastructure locally | Working |
| Validate dependency connectivity | Working |
| Discover source documents | Working |
| Synchronize source metadata | Working |
| Detect changed content | Working |
| Avoid duplicate sequential registration | Working |
| Create document versions | Working |
| Preserve historical raw document content | Working |
| Detect corrupted artifacts | Working |
| Claim jobs across independent database connections | Working in tests |
| Retry failed jobs | Working in tests |
| Recover stale jobs | Working in tests |
| Reject stale worker finalization | Working in tests |
| Parse Markdown/PDF/DOCX | Working for tested cases |
| Normalize Arabic and English content | Working for tested cases |
| Persist structured parsed artifacts | Working in tests |
| Process all real document versions end-to-end | Not yet verified |
| Activate indexed document versions | Not started |
| Detect source deletion | Not started |
| Enforce document permissions | Not started |
| Generate chunks | Not started |
| Generate embeddings | Not started |
| Populate and manage vector indexes | Not started |
| Retrieve relevant evidence | Not started |
| Rerank evidence | Not started |
| Generate LLM answers | Not started |
| Provide source citations to users | Not started |
| Evaluate RAG answer quality | Not started |
| Deploy an end-user application | Not started |

## 3.8 Confirmed automated test inventory

| Test category | Passing tests |
|---|---:|
| Application and database integrity | 9 |
| Hashing and registration | 9 |
| Connectors and synchronization | 9 |
| Artifact storage and integration | 10 |
| Job claiming and lifecycle | 12 |
| Worker integration | 7 |
| Recovery and fencing | 9 |
| Markdown parser | 9 |
| Parser registry | 4 |
| PDF parser | 8 |
| DOCX parser | 8 |
| Normalization | 14 |
| Parsed artifact persistence | 7 |
| **Total confirmed** | **115** |

The tests establish correctness of specific software behaviors. They do not establish retrieval effectiveness, language model accuracy, production scalability, security compliance or complete code coverage.

---

# 4. Decisions Made and Their Rationale

The following decisions were documented or implemented during the project.

It is important to distinguish decisions the learner participated in selecting from implementation details introduced primarily by the mentor.

| Technical decision | Rationale | Status |
|---|---|---|
| RAG instead of fine-tuning as the primary knowledge mechanism | Corporate information changes frequently; updating external knowledge is more practical than repeatedly retraining a model | Agreed |
| Open-source-first architecture | Learn the underlying engineering mechanisms before relying on managed services | Agreed and followed |
| Event-driven synchronization with reconciliation | React to changes while retaining a mechanism to recover missed events | Designed; manual synchronization implemented |
| Separate ingestion and query paths | Keep expensive document processing independent of user-facing request latency | Ingestion foundation implemented; query path pending |
| Asynchronous ingestion workers | Support durable processing, retries and independent execution | Implemented and tested |
| Modular monolith | Reduce operational complexity while retaining clear component boundaries | Implemented structurally |
| PostgreSQL for authoritative application state | Relational constraints, transactions, document identities and processing lifecycle | Implemented |
| Qdrant as a derived vector index | Specialized semantic retrieval and metadata filtering | Infrastructure only |
| Separate immutable artifact storage | Ensure workers process the correct content even after the original source changes | Implemented |
| Stable document identity separate from document versions | Preserve identity while allowing content to evolve | Implemented |
| SHA-256 content hashing | Detect changes and deduplicate identical content | Implemented |
| Source-scoped external identifiers | Avoid collisions between independently managed source systems | Implemented |
| Content-addressable storage | Stable content references, deduplication and integrity verification | Implemented |
| Atomic file publication using hard links | Prevent partially written files from appearing as completed artifacts and avoid overwrites | Implemented and tested |
| One database transaction per source synchronization | Preserve consistency within each source operation while isolating different sources | Implemented |
| Row-level locking for document updates | Reduce concurrent update conflicts when modifying an existing document | Implemented; incomplete concurrency protection |
| `FOR UPDATE SKIP LOCKED` for job claiming | Allow multiple workers to claim available jobs without waiting on already-locked jobs | Implemented and tested |
| Separate claim and finalization transactions | Avoid holding a database transaction open during potentially expensive processing | Implemented |
| Attempt-limited retry handling | Recover from temporary failures without retrying indefinitely | Implemented |
| Five-minute processing timeout | Provide a configurable initial mechanism for identifying stale jobs | Implemented |
| Attempt-count-based fencing | Prevent recovered jobs from being finalized by an outdated worker attempt | Implemented and tested |
| Block-based structured document representation | Preserve headings, paragraphs, tables, sections and page references for future chunking and citations | Implemented |
| Parser registry and abstract interfaces | Decouple the ingestion pipeline from file-format-specific libraries | Implemented |
| Conservative bilingual normalization | Remove formatting noise while preserving Arabic characters, diacritics, numbers and meaning | Implemented |
| Separate raw and parsed artifacts | Avoid unnecessary repeated parsing and support traceability | Implemented |
| Parser and normalization version metadata | Improve reproducibility and support future reprocessing | Implemented |
| Permission filtering before retrieval | Avoid retrieving unauthorized documents into application or LLM context | Designed; not implemented |
| Delayed version activation | Avoid exposing an updated version before it has been successfully indexed | Designed; not implemented |
| Evaluation from the beginning | Treat system quality as measurable rather than relying on subjective chatbot demonstrations | Software testing implemented; RAG evaluation pending |

## 4.1 Important architectural trade-offs

### PostgreSQL queue versus a dedicated message broker

A PostgreSQL-backed queue was chosen because the database was already required for document lifecycle management. It also simplifies transactional registration of document versions and their associated jobs.

The trade-offs include increased database workload, polling overhead and the need to implement recovery and retry behavior manually.

A dedicated service such as Azure Service Bus or RabbitMQ may become preferable under different scaling or integration requirements. No throughput comparison has been conducted.

### Local artifact storage versus object storage

Local storage was selected for cost, simplicity and compatibility with the development environment.

Its limitations include shared-filesystem requirements for multiple workers across hosts, backup management, operational durability and the absence of object-storage-native access policies.

Azure Blob Storage or S3 remains a future alternative.

### Modular monolith versus microservices

The project does not currently justify the complexity of independently deployed services for every component.

The modular architecture provides code-level separation while avoiding unnecessary network communication, distributed deployment and service coordination.

Independent scaling of ingestion workers and model runtimes remains part of the intended architecture.

### Building custom components versus using Azure managed services

| Current implementation | Potential Azure equivalent |
|---|---|
| Filesystem connector | SharePoint or enterprise data connectors |
| Local artifact storage | Azure Blob Storage |
| PostgreSQL job queue | Azure Service Bus |
| Local PostgreSQL | Azure Database for PostgreSQL |
| PyMuPDF and python-docx | Azure AI Document Intelligence |
| Qdrant | Azure AI Search |
| Future model runtime | Microsoft Foundry model deployments |
| Basic Python logs | Azure Monitor and Application Insights |

These mappings were discussed to connect the project with enterprise AI engineering requirements. They have not been implemented or validated in Azure.

---
# 5. Concepts Covered and Demonstrated Understanding

## 5.1 Assessment methodology

This section evaluates demonstrated understanding, not merely exposure to a concept or successful execution of supplied code.

The assessment uses the following definitions:

- **Strong:** The learner independently explains the concept, applies it appropriately, and demonstrates the reasoning behind the decision.
- **Partial:** The learner demonstrates some understanding or practical application, but independent explanation, implementation or trade-off analysis remains incomplete.
- **Weak:** There is little evidence of independent understanding. The concept may have been explained by the mentor and implemented successfully, but has not been adequately demonstrated by the learner.

A weak rating does not necessarily mean that the learner lacks the knowledge. In many cases, it means that understanding has not yet been tested.

## 5.2 Requirements and system design

| Concept | Rating | Evidence and limitations |
|---|---|---|
| RAG fundamentals | Partial | Prior practical experience and appropriate selection of RAG for changing enterprise knowledge |
| RAG versus fine-tuning | Partial | Identified retraining cost and changing information; explanation requires greater technical depth |
| RAG versus structured API access | Strong | Correctly distinguished document questions from employee-specific information requiring structured system access |
| RAG versus agentic workflows | Strong | Correctly identified when a request requires an action rather than knowledge retrieval |
| Enterprise use-case identification | Partial | Participated in selecting use cases and business requirements |
| Functional requirements | Partial | Contributed to requirements discussions but has not independently reproduced a complete requirements specification |
| Non-functional requirements | Partial | Participated in defining performance, quality and security targets |
| System design | Partial | Participated in architectural decisions; independent architecture walkthrough remains pending |
| Architecture Decision Records | Partial | Six ADRs were produced, but independent authorship and defense were not fully demonstrated |
| Event-driven architecture | Partial | Selected this approach; implementation and failure-mode reasoning remain pending |
| Asynchronous processing | Partial | Selected asynchronous ingestion and implemented a worker using provided code |
| Separation of ingestion and query paths | Partial | Exposed to the design; formal interview question deferred |
| Modular monolith versus microservices | Weak | Architecture selected, but independent trade-off explanation deferred |
| Cross-store consistency | Weak | Discussed during architecture design; implementation and independent explanation pending |
| Multi-tenant and permission-aware architecture | Weak | Pre-filtering selected, but access-control implementation and security reasoning remain untested |

The learner showed their clearest independent reasoning when deciding **which type of AI system is appropriate for a particular business problem**.

## 5.3 Backend engineering and infrastructure

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Python development environment | Strong | Independently operates the environment and executes development commands |
| Dependency management with uv | Partial | Successfully uses the tool; deeper dependency management knowledge not assessed |
| Docker and Docker Compose | Strong | Successfully operates containers and validates service availability; advanced container internals not assessed |
| Environment configuration | Partial | Implemented settings and environment files using provided guidance |
| FastAPI | Partial | Application and endpoints implemented; independent API development not assessed |
| Liveness versus readiness | Partial | Successfully validated dependency failure and recovery |
| PostgreSQL connectivity | Partial | Database created and queried successfully |
| SQL queries and verification | Partial | Executes validation queries; independent query construction has not been extensively demonstrated |
| Git workflow | Strong | Consistently commits, pushes and verifies repository status |
| Logging | Partial | Uses logs and recognizes errors; structured observability remains pending |
| Error diagnosis | Partial | Reports useful tracebacks and validates fixes; most root-cause analysis was mentor-led |
| Resource management | Partial | Has practical experience checking memory, containers and GPU resources |

## 5.4 Database engineering

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Relational data modeling | Partial | Four models implemented; independent schema design not yet assessed |
| Primary and foreign keys | Partial | Used throughout the schema |
| Composite foreign keys | Weak | Implemented to enforce version ownership; explanation deferred |
| Unique and check constraints | Partial | Negative integration tests confirmed constraint enforcement |
| SQLAlchemy ORM | Weak | Significant implementation completed from supplied code; independent coding not demonstrated |
| Database transactions | Weak | Used extensively, but conceptual review was postponed |
| `flush()` versus `commit()` | Weak | Explained by mentor; learner explicitly postponed detailed understanding |
| Rollback and transaction isolation | Weak | Encountered and fixed rollback warnings using provided guidance |
| Connection pooling | Weak | Configured using supplied code; parameter trade-offs not independently discussed |
| Alembic migrations | Partial | Generated and applied migrations successfully |
| Migration downgrade | Weak | Not practically tested |
| Active-version ownership | Partial | Database constraint implemented and verified; activation service pending |
| Cross-database consistency | Weak | PostgreSQL/Qdrant consistency remains an open architectural topic |

Database knowledge is one of the largest differences between the sophistication of the implemented code and the sophistication of the learner's demonstrated understanding.

## 5.5 Data ingestion and synchronization

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Source connector abstraction | Partial | Implemented common connector contracts and filesystem implementation |
| Dependency inversion | Weak | Explained and applied, but independent explanation postponed |
| Abstract base classes | Weak | Used repeatedly through mentor-provided implementations |
| Dependency injection | Weak | Used in connectors, storage, parsers and workers; understanding not independently assessed |
| Pydantic data contracts | Partial | Implemented and used successfully |
| Document identity | Partial | Observed stable document identity across versions |
| Document versioning | Partial | Successfully performed real version-update experiment |
| Content hashing | Partial | Successfully verified content change detection and artifact recovery |
| Idempotency | Partial | Observed repeated registration and synchronization behavior; deeper concurrency implications not assessed |
| Metadata management | Partial | Selected date/time metadata and implemented document metadata fields |
| Source reconciliation | Partial | Successfully reconciled 16 document versions |
| Content-addressable storage | Partial | Demonstrated operational use; internal guarantees and trade-offs not independently explained |
| Deduplication | Partial | Verified repeated content produces the same artifact reference |
| Data integrity verification | Partial | Observed and tested hash-based integrity checks |
| Path traversal protection | Weak | Implemented basic protection through supplied code; security reasoning not tested |

## 5.6 Concurrency, reliability and workers

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Durable job queues | Partial | Implemented and tested queue behavior |
| Job state machines | Partial | Exposed to job lifecycle and retry transitions |
| Database row-level locking | Weak | Used in supplied code; independent explanation deferred |
| `FOR UPDATE SKIP LOCKED` | Weak | Integration test passed across connections; underlying locking behavior not independently explained |
| Concurrent artifact writes | Weak | Test passed using `ThreadPoolExecutor`; concurrency review deferred |
| Atomic filesystem operations | Weak | Implemented hard-link publication; failure guarantees not independently assessed |
| Retry strategies | Partial | Implemented attempt limits and observed expected job transitions |
| Retry backoff | Weak | Discussed but not implemented |
| Stale-job recovery | Weak | Implemented and tested; independent design reasoning not demonstrated |
| Fencing tokens | Weak | Implemented using attempt counts; explanation and limitations require review |
| At-least-once processing | Weak | Identified as a deferred review concept |
| Exactly-once processing limitations | Weak | Not independently discussed |
| Transactional finalization | Weak | Implemented but atomicity and crash behavior require review |
| Orphan artifact management | Weak | Recognized as an architectural limitation; no implementation |
| Worker heartbeats and leases | Weak | Discussed as missing functionality |

This area requires a focused review. The learner should not claim mastery of distributed processing or concurrency simply because the implementation passes integration tests.

## 5.7 Document processing

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Document parsing | Partial | Implemented three parsers and inspected real parsing output |
| Structured document representation | Partial | Observed block types, ordering and section hierarchy |
| MIME-type routing | Partial | Implemented parser selection |
| Markdown parsing | Partial | Successfully parsed an actual knowledge document |
| PDF extraction | Partial | Tested basic text extraction and page references |
| DOCX extraction | Partial | Implemented extraction of headings, paragraphs, lists and tables |
| Arabic text normalization | Partial | Validated examples that preserve Arabic characters, numbers and diacritics |
| Unicode normalization | Weak | Implemented NFC normalization; independent explanation not demonstrated |
| OCR limitations | Partial | Aware of the distinction between text-based and scanned documents |
| Document layout preservation | Partial | Exposed to the importance of headings, tables and page references |
| JSON serialization | Partial | Used to persist and restore structured documents |
| Reproducible document processing | Partial | Implemented parser and normalization version fields |
| Structure-aware chunking | Weak | Motivation discussed; implementation pending |
| Citation provenance | Partial | Designed metadata that can support future citations; citation generation pending |

## 5.8 Software testing

| Concept | Rating | Evidence and limitations |
|---|---|---|
| Running automated tests | Strong | Consistently runs tests and reports exact results |
| Unit testing | Partial | Exposure through hashing, parser and normalization tests |
| Integration testing | Partial | Successfully executes database and worker integration tests |
| Negative testing | Partial | Validates expected failure scenarios |
| Pytest fixtures | Weak | Implemented using supplied code; detailed review postponed |
| Mocking and monkeypatching | Weak | Used in supplied tests; independent exercise deferred |
| Parameterized testing | Weak | Used in recovery/fencing tests; independent understanding not assessed |
| Test isolation | Partial | Separate database and temporary artifact storage used |
| Transaction-based test cleanup | Weak | Implemented and debugged with guidance |
| Concurrency testing | Weak | Tests executed, but design and interpretation not independently demonstrated |
| Test coverage versus product quality | Partial | The distinction was explained; understanding has not been independently verified |
| Writing tests independently | Weak | Most test code was provided by the mentor |

The learner explicitly requested that multiple test batches be supplied at once, with explanations deferred until later. This accelerated delivery but reduced the opportunities to assess independent testing ability.

## 5.9 Core RAG concepts not yet assessed in this project

These concepts are particularly important because they are central to the target AI Engineer role.

| Concept | Demonstrated understanding in Muqran |
|---|---|
| Embedding model selection | Weak — not assessed here |
| Embedding dimensions and similarity metrics | Weak — not assessed here |
| Dense versus sparse retrieval | Weak — not assessed here |
| Hybrid retrieval and rank fusion | Weak — not assessed here |
| Cross-encoder reranking | Weak — not assessed here |
| ANN indexes and HNSW | Weak — not assessed here |
| Chunk size and overlap trade-offs | Weak — not assessed here |
| Multilingual embedding evaluation | Weak — not assessed here |
| Recall@K and MRR | Partial — Recall@5 identified as a target, not implemented |
| Context window management | Weak — not assessed here |
| Context engineering | Weak — not assessed here |
| Grounded answer generation | Weak — not assessed here |
| Faithfulness and hallucination evaluation | Weak — not assessed here |
| Citation validation | Weak — not assessed here |
| Abstention strategies | Weak — not assessed here |
| RAG failure diagnosis | Partial — discussed, but no systematic evaluation pipeline |
| LLM deployment and inference optimization | Weak — not assessed within Muqran |

**Important qualification:** These ratings are specific to evidence from this project. They should not overwrite the learner's previous RAG experience, local inference experiments, Azure certification preparation or other professional projects.

For example, the learner previously performed quantization, context-length and concurrency experiments using local language models. That is useful prior experience, but it has not yet been integrated into Muqran.

---

# 6. Open Issues, Bugs and Unfinished Tasks

## 6.1 Immediate unfinished work

| Task | Priority | Current state |
|---|---|---|
| Execute Step 15 integration tests | Critical | Ten tests supplied; execution unconfirmed |
| Validate processing of all 16 real versions | Critical | Not performed or confirmed |
| Verify parsed artifact references and processing metadata | High | Verified in tests only |
| Complete Day 07 documentation | High | Pending |
| Commit and push Day 07 | High | Pending |
| Complete deferred technical review | Critical for interviews | Pending |
| Complete deferred coding exercises | High | Pending |

## 6.2 Known implementation issues

### A. Job lifecycle semantics are becoming ambiguous

The original ingestion job was intended to represent document ingestion, but the current worker marks a job `completed` after successful parsing.

At this point, the corresponding document version remains `pending`, because chunking and indexing have not occurred.

This was an intentional temporary implementation choice. However, it must be resolved before continuing.

Potential approaches include:

- Introduce stage-specific jobs for parsing, chunking and indexing.
- Model intermediate processing states.
- Keep one ingestion job open until the complete pipeline succeeds.

The next mentor should resolve this decision before consuming all real pending jobs. Otherwise, the subsequent indexing pipeline may have no eligible jobs to process without manual state manipulation.

### B. Concurrent first-time document registration

Existing-document registration uses row-level locking, but a document that does not yet exist cannot be locked in the same way.

Two simultaneous registration attempts could race to create the same document. The uniqueness constraint provides a final integrity guarantee, but the application does not yet handle the conflict gracefully.

### C. Access groups are not persisted or enforced

The `SourceDocument` contract includes an `access_group`, but the database schema does not yet implement a complete authorization model.

There is no end-to-end permission-aware retrieval.

**The system must not be described as secure or permission-aware in its current state.**

### D. Metadata changes are not fully tracked

The current change-detection mechanism primarily compares content hashes.

Some document-level metadata, such as titles and departments, can be updated without creating a new version. However, changes to permissions, effective dates, document language and other version-level metadata require a more deliberate strategy.

This is particularly important for enterprise policies whose access permissions may change without changing the file contents.

### E. Source deletion is not implemented

The schema contains soft-deletion support, but synchronization does not yet detect removed documents or revoke their availability.

A previously indexed document could remain searchable after its removal from a source unless deletion reconciliation and index cleanup are implemented.

### F. Artifact storage and PostgreSQL are not transactionally atomic

Artifact files are written independently of PostgreSQL transactions.

If an artifact is successfully stored but its database transaction fails, an unreferenced file may remain.

The current design relies on content-addressed deduplication but does not implement orphan artifact cleanup.

### G. Worker recovery is incomplete

The worker implements stale-job recovery using a configurable timeout and attempt-based fencing.

Missing features include:

- Retry backoff and scheduling.
- Failure classification.
- Heartbeats or renewable leases.
- Recovery from database connection failures.
- External side-effect fencing.
- Actual process-crash and restart testing.
- Graceful shutdown during long-running operations.

The current mechanism protects database job finalization, not every possible side effect of document processing.

### H. Permanent errors are retried unnecessarily

Unsupported document formats, malformed documents and some missing-content conditions are currently treated similarly to transient failures.

A production-oriented system should distinguish permanent processing failures from temporary infrastructure failures.

### I. Artifact durability and security are incomplete

The local artifact store provides integrity checking and atomic publication, but not complete filesystem crash durability, protection from external modification, cross-host availability or production storage access control.

### J. Test infrastructure assumes mostly sequential execution

Several integration tests rely on shared `muqran_test` infrastructure and explicitly committed test records.

This works for the demonstrated sequential test suite but may require redesign before parallel test execution or multiple isolated CI jobs.

## 6.3 Document processing limitations

| Area | Limitation |
|---|---|
| PDF | Basic text extraction; no robust heading, table or complex layout detection |
| Arabic PDF | Complex Arabic text extraction and reading order not adequately validated |
| OCR | Not implemented |
| Scanned documents | No supported OCR processing path |
| DOCX | Complex merged tables, custom styles, images, headers and footers not fully supported |
| Markdown | Advanced syntax and nested formatting are not represented comprehensively |
| Source MIME validation | Primarily inferred from file type; robust content validation pending |
| Large files | File-size limits, memory constraints and parser resource limits not implemented |
| Malicious documents | Untrusted document processing controls not comprehensively implemented |
| Normalization | Conservative rules implemented; impact on retrieval quality unmeasured |
| Reprocessing history | Only the current parsed artifact reference is stored per document version |
| Parser licensing | PyMuPDF licensing should be reviewed before commercial deployment |

The current knowledge dataset primarily consists of Markdown documents. PDF and DOCX functionality was tested using synthetic documents generated in memory, rather than a representative enterprise document collection.

## 6.4 RAG-specific unfinished work

The entire serving pipeline remains to be implemented:

| Component | State |
|---|---|
| Chunking strategies | Not started |
| Chunk metadata and provenance | Not started |
| Chunk persistence | Not started |
| Embedding model selection | Not started |
| Embedding generation | Not started |
| Vector index schema | Not started |
| Index update and activation workflow | Not started |
| Dense retrieval | Not started |
| Sparse retrieval | Not started |
| Hybrid retrieval | Not started |
| Metadata filtering | Not started |
| Permission-aware retrieval | Not started |
| Reranking | Not started |
| Context assembly | Not started |
| LLM integration | Not started |
| Streaming generation | Not started |
| Citation generation | Not started |
| Abstention | Not started |
| Conversation management | Not started |
| Retrieval evaluation | Not started |
| Answer evaluation | Not started |

## 6.5 Product and operational limitations

The following were discussed or included in the original project scope, but have not been implemented:

- Employee-facing web application.
- Administration and monitoring dashboard.
- Authentication and identity integration.
- Automated synchronization from external enterprise platforms.
- Continuous integration and automated deployment.
- Production hosting.
- Distributed tracing and operational metrics.
- Load testing.
- Security testing.
- Data retention and garbage collection policies.
- Backup and disaster recovery procedures.
- Azure service integration.

No claim of compliance with Saudi enterprise privacy, data governance or cybersecurity requirements has been established.

---

# 7. Honest Assessment: AI Engineer Interview Readiness

## 7.1 Overall assessment

The learner has a useful practical foundation, prior AI engineering exposure and a realistic understanding of enterprise AI use cases.

However, Muqran currently demonstrates **data ingestion engineering more than end-to-end AI engineering**.

The project contains substantial software infrastructure, including elements that are more sophisticated than those found in many introductory RAG tutorials. Nevertheless, the most important AI-specific components have not been implemented in this project.

There are two separate issues:

1. **Implementation completeness:** The RAG serving and evaluation pipelines are missing.
2. **Knowledge ownership:** Much of the existing implementation has not been independently explained, reproduced or modified by the learner.

Both need attention.

## 7.2 Gaps most likely to hurt in an interview

| Gap | Priority |
|---|---|
| Independent technical reasoning | Critical |
| RAG retrieval and evaluation depth | Critical |
| End-to-end system design | High |
| Debugging and independent coding | High |
| Database transactions and consistency | High |
| Enterprise security and permissions | High |
| Azure implementation and service selection | High |
| Advanced filesystem and worker internals | Moderate |

Qualitative interview-risk assessment, not measured competency scores or probabilities of interview failure.

### Gap 1 — Explaining code that the learner did not independently design

This is the most immediate concern.

The learner can demonstrate a repository containing transaction handling, database constraints, atomic storage, worker recovery and concurrency protection. An interviewer may naturally ask follow-up questions about those components.

Examples:

- Why is `flush()` used instead of `commit()`?
- What does `SKIP LOCKED` guarantee?
- Why is a job claimed in a separate transaction?
- What happens if a worker crashes immediately after committing its claim?
- Why does fencing require an ownership check?
- What happens if PostgreSQL commits but Qdrant fails?
- Why does a successful integration test not prove exactly-once processing?

At present, the learner has not independently demonstrated sufficient depth on several of these topics.

The project could create difficult interview follow-ups if presented without an appropriate explanation of the learner's actual contribution.

### Gap 2 — Retrieval engineering

For an AI Engineer or LLM Engineer role focused on enterprise RAG, interviewers are likely to care deeply about:

- Chunking and document representation.
- Embedding model selection.
- Dense, sparse and hybrid search.
- Similarity metrics.
- Metadata filtering.
- Cross-encoder reranking.
- Retrieval latency and accuracy.
- Retrieval failure analysis.
- Multilingual retrieval performance.

The learner has previous exposure to several of these concepts, but Muqran currently provides no measured evidence of them.

This is the next major implementation priority.

### Gap 3 — Evaluation and diagnosis

The learner should be able to diagnose a bad RAG answer systematically.

For example, an incorrect answer could originate from:

- Missing or stale source knowledge.
- Document extraction errors.
- Poor chunk boundaries.
- Inadequate embeddings.
- Retrieval ranking errors.
- Incorrect permission or metadata filters.
- Context assembly problems.
- Prompt design.
- LLM generation errors.

The current project does not yet provide an evaluation framework that distinguishes these failure categories.

Having 115 passing tests is valuable, but it cannot answer whether the system retrieves the right evidence or generates a faithful response.

### Gap 4 — Independent system design

The learner has participated in design decisions, but has not yet completed an independent architecture walkthrough.

A strong candidate should be able to draw the architecture without assistance, explain data ownership, identify failure modes, and adapt the design to changes in requirements.

The learner should also be able to explain when a simpler design is preferable.

An interviewer may ask why a small deployment needs a durable database queue and sophisticated versioning rather than a simpler managed ingestion pipeline. The answer should depend on actual business requirements, not on a desire to maximize technical complexity.

### Gap 5 — Enterprise authorization and security

The project was designed around enterprise knowledge, making permission management particularly important.

The learner needs to demonstrate understanding of identity, group membership, access-control metadata, pre-filtering, post-retrieval validation, permission revocation, indirect prompt injection, data residency considerations and auditability.

Currently, access-control enforcement is not implemented.

### Gap 6 — Independent implementation and debugging

The development workflow has generally been:

```text
Mentor supplies implementation
        ↓
Learner adds or modifies files
        ↓
Learner runs linting and tests
        ↓
Learner reports results
        ↓
Mentor diagnoses errors
        ↓
Development continues
```

This workflow is effective for guided exposure and rapid progress, but it does not sufficiently exercise independent problem-solving.

The learner needs opportunities to:

- Write a component from requirements without receiving the complete implementation.
- Design tests before seeing the solution.
- Diagnose failures without being given the root cause immediately.
- Modify existing code in response to a new requirement.
- Explain why the resulting implementation is correct.

### Gap 7 — Azure certification versus practical enterprise implementation

The learner's reported Azure AI-103 achievement is a useful foundation.

However, Muqran does not yet demonstrate Azure integration. The learner should connect certification knowledge to practical architectural decisions, especially around managed search, document processing, model deployment, identity, storage and monitoring.

The objective should be to demonstrate service selection and implementation reasoning rather than simply listing Azure service names.

## 7.3 Existing strengths

The assessment should not overlook what the learner has actually demonstrated.

| Strength | Evidence |
|---|---|
| Business problem classification | Distinguished RAG, structured API access and agentic workflows |
| Practical engineering discipline | Consistently validates implementations before moving forward |
| Development environment management | Successfully operates Python, WSL, Docker and database tooling |
| Git discipline | Regular commits and verification of repository status |
| Attention to reliability | Participated in decisions concerning versioning, durability and failure recovery |
| Practical AI background | Previous RAG, local inference, benchmarking and Azure learning experience |
| Awareness of learning gaps | Explicitly requested a pause to understand concepts rather than blindly continuing implementation |
| Persistence during debugging | Successfully resolved environment, import, linting and integration issues with guidance |

The learner's strongest opportunity is to combine existing AI-specific experience with the engineering foundations developed in Muqran.

## 7.4 Previously demonstrated interview performance

During the initial requirements discussions, scenario-based interview questions were used.

Recoverable assessments include:

| Interview topic | Recorded assessment |
|---|---:|
| RAG versus fine-tuning | 6/10 |
| Selecting between RAG, structured API access and agentic actions | 8/10 |

The complete verbatim answers and a consistent record of every initial interview score are not available in the current handover context. I would not assign additional precise scores from incomplete records.

No comprehensive mock interview covering Days 02–07 has been completed.

---

# 8. Recommended Handover Strategy for the New Mentor

This is an additional recommendation based on the project's current state and the learner's stated objective.

## Phase A — Close the current engineering milestone

Complete the remaining Day 07 work, but first resolve how parsed documents will transition into subsequent indexing stages.

**Exit criteria:**

- All existing and new tests pass.
- The real knowledge dataset can be processed successfully.
- Parsed artifacts can be restored and inspected.
- Job completion semantics are clearly defined.
- Day 07 documentation and repository changes are committed.

Do not expand the ingestion infrastructure with unrelated features during this phase.

## Phase B — Technical ownership checkpoint

Allocate approximately two focused learning days before adding more substantial features.

The objective is to convert existing implementation exposure into independently demonstrated knowledge.

| Review module | Required demonstration |
|---|---|
| Requirements | Explain why the system needs RAG and where RAG is inappropriate |
| Architecture | Draw the complete architecture from memory |
| Data modeling | Explain the four database entities and their relationships |
| Synchronization | Explain document identity, hashing, idempotency and versioning |
| Reliability | Explain job claiming, retries, stale-job recovery and fencing |
| Document processing | Explain parsing, normalization and structured output |
| Testing | Independently write at least one unit test and one integration test |
| Azure mapping | Redesign the current architecture using appropriate managed services |

The review should prioritize interview-relevant understanding rather than attempting to teach every internal detail of PostgreSQL or filesystem implementation.

## Phase C — Build a complete RAG vertical slice

After the review, prioritize a minimal complete working system.

```text
Existing Enterprise Documents
    ↓
Parsed Document Artifacts
    ↓
Structure-aware Chunking
    ↓
Multilingual Embeddings
    ↓
Qdrant Index
    ↓
Semantic Retrieval
    ↓
LLM Generation
    ↓
Cited Answer
    ↓
Measured Quality Evaluation
```

Once this vertical slice works, progressively introduce hybrid retrieval, reranking, version activation, permission enforcement and optimization.

Any version exposed to actual restricted enterprise data should have appropriate authorization and security controls implemented first.

## Phase D — Evidence-driven engineering

Future work should produce experiment results rather than only implementation milestones.

Examples of valuable experiments include:

| Experiment | Evidence to produce |
|---|---|
| Fixed-size versus structure-aware chunking | Recall@5 comparison |
| Multilingual embedding model A versus B | Arabic/English retrieval quality and latency |
| Dense versus hybrid retrieval | Recall@K and ranking quality |
| Reranking enabled versus disabled | Quality improvement and additional latency |
| Different top-K values | Answer quality, token consumption and latency |
| Quantized versus higher-precision LLM | Correctness, throughput and VRAM usage |
| Document version update | Time until updated knowledge becomes retrievable |
| Unauthorized retrieval attempt | Evidence of permission enforcement |
| Concurrent user requests | P50/P95 latency and throughput |
| Unsupported questions | Abstention effectiveness |

These experiments will produce stronger interview material than simply increasing the number of application files or automated tests.

## 8.1 Deferred interview question bank

These are realistic practice questions derived from the work completed so far. They are not verified questions from specific employers.

| # | Question |
|---:|---|
| 1 | When would you choose RAG instead of fine-tuning? |
| 2 | When should an enterprise assistant use an API instead of document retrieval? |
| 3 | Design a bilingual enterprise RAG system for 500 employees. |
| 4 | Why would you separate ingestion from query processing? |
| 5 | Why use PostgreSQL and Qdrant together? |
| 6 | Which database should be the source of truth, and why? |
| 7 | How would you maintain consistency between PostgreSQL and Qdrant? |
| 8 | How do you detect document updates without reprocessing unchanged files? |
| 9 | What is idempotency, and how does your ingestion pipeline implement it? |
| 10 | Why separate document identity from document version identity? |
| 11 | What happens if a document is updated while its previous version is being processed? |
| 12 | Why preserve immutable raw document artifacts? |
| 13 | What happens if artifact storage succeeds but the database transaction fails? |
| 14 | What is the difference between `flush()`, `commit()` and `rollback()`? |
| 15 | How do you prevent two workers from claiming the same job? |
| 16 | What does `FOR UPDATE SKIP LOCKED` actually guarantee? |
| 17 | How do you recover a job after a worker crashes? |
| 18 | What is a fencing token, and why is it necessary? |
| 19 | Can your current architecture guarantee exactly-once processing? |
| 20 | Which failures should be retried, and which should not? |
| 21 | How would you detect document deletion and permission changes? |
| 22 | Why preserve headings, sections and tables during document parsing? |
| 23 | What are the limitations of PDF extraction, especially for Arabic documents? |
| 24 | How would you choose a text normalization strategy for multilingual RAG? |
| 25 | What is the difference between unit, integration and end-to-end testing? |
| 26 | When would you use mocking instead of a real database? |
| 27 | Does having 115 passing tests mean the RAG system is accurate? |
| 28 | How would you investigate an incorrect RAG answer? |
| 29 | Why did you choose a modular monolith instead of microservices? |
| 30 | How would you redesign this system using Azure managed services? |

## 8.2 Suggested competency scoring method

For each major concept, the new mentor can evaluate the learner on four levels:

| Level | Requirement |
|---:|---|
| 1 | Can define the concept |
| 2 | Can explain why it is used in Muqran |
| 3 | Can implement or modify the relevant component independently |
| 4 | Can defend trade-offs, identify failure modes and propose alternatives |

For core AI engineering concepts, the target should be Level 3 or 4.

For specialized backend and filesystem internals, Level 2 or 3 may be sufficient depending on the target job description.

---

# Final Handover Statement

**Muqran is currently a tested enterprise document ingestion and processing foundation, not yet a complete Enterprise RAG system.**

The project has achieved:

- Six completed learning milestones.
- A structured architecture and documented technical decisions.
- Three registered knowledge sources.
- Fifteen synthetic enterprise documents.
- Sixteen document versions and associated ingestion jobs.
- Sixteen verified immutable raw artifacts.
- Tested document registration and synchronization.
- Tested worker claiming, retry, recovery and fencing mechanisms.
- Markdown, PDF and DOCX processing.
- Bilingual text normalization.
- Parsed artifact persistence.
- 115 confirmed passing automated tests.

The immediate priorities are to finish Day 07, review the existing architecture and code independently, and then build and evaluate the complete retrieval-to-generation pipeline.

The greatest risk is not that the learner has covered too little material. It is that the implementation has progressed faster than the learner's demonstrated technical ownership.

The greatest opportunity is to use the existing project as a practical laboratory for interview preparation, rather than treating it as a code-generation exercise.

**The next mentor should not restart the project from scratch.** They should retain the useful foundations, simplify unnecessary complexity where appropriate, assess independent understanding, and redirect the remaining time toward measurable RAG quality and interview readiness.

### Handover evidence limitations

This report is based on the recorded project conversations, implementation instructions, reported terminal outputs, previous architectural discussions and recoverable project-scope context. I have not performed a fresh line-by-line audit of the current GitHub repository or independently executed the test suite.

The remaining 23-day schedule is a proposed continuation, not a previously frozen syllabus. Competency ratings represent demonstrated understanding in the available conversations, not a comprehensive examination of the learner's abilities.
