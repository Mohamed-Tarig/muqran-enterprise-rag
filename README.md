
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
- [Project Handover & 30-Day Plan](docs/PROJECT_HANDOVER.md)
- [Learning Reviews](docs/learning/)

## Project Status

Under active development.

Current phase: Milestone 03 complete. Structure-aware chunking, multilingual embeddings, Qdrant index generations, permission-filtered retrieval with a PostgreSQL guard, and measured retrieval quality: Recall@5 0.97, MRR 0.91, zero permission leaks, about 17 ms p50. Next: answer generation with citations and abstention, then hybrid search and reranking.

## Disclaimer

Muqran Technologies is a fictional company created to simulate a realistic enterprise environment.
