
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

Current phase: Milestone 06 complete. Hybrid retrieval: BM25 sparse vectors with Arabic normalization, fused with dense search by RRF inside one Qdrant query (ACL filter in every branch), over the question and its translation. Document-ID lookups found at rank 1: 34% → 83%. Cross-lingual questions: 12/12. A cross-encoder reranker was evaluated and left off: it demoted official and conflicting sources. End to end: 80% judged correct, 100% abstention on unanswerable and restricted questions, 0.9% false abstention, zero leaks, about 2.2 s p50. Earlier milestones: authenticated API with directory-resolved authorization, audit and metrics ([API.md](docs/API.md), [SECURITY.md](docs/SECURITY.md)). See [ADR-011](docs/adr/011-hybrid-retrieval.md). Next: performance and deployment.

## Disclaimer

Muqran Technologies is a fictional company created to simulate a realistic enterprise environment.
