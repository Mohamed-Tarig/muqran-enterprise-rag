
# Muqran Knowledge Hub

A production-oriented, bilingual Enterprise Retrieval-Augmented Generation (RAG) system for a simulated technology and consulting company.

## Project Objective

Build a secure, reliable, measurable, and deployable enterprise knowledge assistant that provides grounded answers with source citations in Arabic and English.

## Planned Capabilities

- Multilingual and hybrid retrieval
- Reranking and grounded answer generation
- Permission-aware knowledge access
- Document lifecycle and version management
- Systematic evaluation and benchmarking
- Automated testing and observability
- Reproducible deployment

## Engineering Principles

- Open-source first
- Evaluation-driven development
- Security by design
- Measurable engineering trade-offs
- Modular and maintainable architecture

## Documentation

- [Project Scope and Requirements](docs/PROJECT_SCOPE.md)
- [System Design and Architecture](docs/SYSTEM_DESIGN.md)
- [Architecture Decision Records (ADRs)](docs/adr/)
- [Enterprise Knowledge Data Model](docs/DATA_MODEL.md)
- [Source Synchronization](docs/SOURCE_SYNCHRONIZATION.md)
- [Ingestion Worker & Artifact Storage](docs/INGESTION_WORKER.md)
- [Simulated Enterprise Corpus & Eval Set](corpus/README.md)
- [Retrieval: Chunking, Embeddings, Indexing & Evaluation](docs/RETRIEVAL.md)
- [Generation: Grounded Answers, Citations & Answer Evaluation](docs/GENERATION.md)
- [Query API](docs/API.md)
- [Security: Threat Model & Prompt-Injection Evaluation](docs/SECURITY.md)
- [Project Handover & 30-Day Plan](docs/PROJECT_HANDOVER.md)
- [Learning Reviews](docs/learning/)

## Project Status

Under active development.

Current phase: Milestone 05 complete. Authenticated API (RS256 bearer tokens with a required scope, groups resolved from the directory on every request and again before release), per-user rate limits, a bounded generation queue, audit-before-release, JSON logs without question text and Prometheus metrics. Answers: 81% judged correct, 100% abstention on unanswerable and restricted questions, zero leaks, about 1.5 s p50. Prompt injection: 0/16 attacks reached the employee, at the cost of withholding answers in 4 cases. See [API.md](docs/API.md) and [SECURITY.md](docs/SECURITY.md). Next: hybrid search and reranking.

## Disclaimer

Muqran Technologies is a fictional company created to simulate a realistic enterprise environment.
