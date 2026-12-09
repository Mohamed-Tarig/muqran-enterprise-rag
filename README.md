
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

## Try It Locally

Prerequisites: Docker, [uv](https://docs.astral.sh/uv/), and Ollama with `qwen3:8b` and `qwen3-embedding:0.6b`. The corpus must have been synchronized and indexed (see [DEPLOYMENT.md](docs/DEPLOYMENT.md)).

```bash
docker compose up -d postgres qdrant
uv run uvicorn app.main:app --port 8000        # the API
uv run python -m scripts.dev_ui                 # browser UI: http://127.0.0.1:8501
```

The browser UI is for development only. It stands in for the identity provider: you pick a directory user, and it signs a token for that user with the development key. Try the same question as Sara (Sales) and as Noura (HR) to see permission-aware answers.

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
- [Performance & Capacity (load tests)](docs/PERFORMANCE.md)
- [Deployment (containers, Azure target)](docs/DEPLOYMENT.md)
- [Project Handover & 30-Day Plan](docs/PROJECT_HANDOVER.md)
- [Learning Reviews](docs/learning/)

## Project Status

Under active development.

Current phase: Milestone 07 complete. Load-tested on one RTX 3060: saturation at about 55–60 completed requests per minute; at the target peak of 10 concurrent users p95 is 12.3 s (target ≤ 15 s) with nothing rejected, and 8 of the 10 seconds is waiting for a GPU slot (retrieval 41 ms, generation 2 s). Above capacity the gate rejects within 130 ms with Retry-After. A mixed test exposed that clients ignoring Retry-After took 88% of the throughput from clients honouring it; the gate now enforces each caller's Retry-After, which restored fairness (polite clients 33 vs 4 per minute). Two generation slots give 36% more throughput than one. One non-root image (API, worker, migrations) runs the whole stack with Docker Compose. The Azure target, release prerequisites and cost model are in [ADR-012](docs/adr/012-azure-deployment-and-cost.md); see [PERFORMANCE.md](docs/PERFORMANCE.md) and [DEPLOYMENT.md](docs/DEPLOYMENT.md). No token streaming, by design: every answer is validated before release.

Milestone 06: BM25 sparse vectors with a bilingual tokenizer (Arabic normalization) in the same Qdrant collection, and query routing: questions that name a document ID or code use hybrid search (RRF, ACL filter in every branch), others use dense. Document-ID lookups found at rank 1: 35% → 86% (p = 2e-6), with no change on ordinary questions. Hybrid-for-everything, query translation and a cross-encoder reranker were built, measured end to end, and left off because they did not improve answers (the reranker demoted official sources). End to end: 82% judged correct, 100% abstention on unanswerable and restricted questions, zero leaks, 0/16 injection attacks, about 1.5 s p50. Earlier: authenticated API, directory-resolved authorization, audit and metrics ([API.md](docs/API.md), [SECURITY.md](docs/SECURITY.md)). See [ADR-011](docs/adr/011-hybrid-retrieval.md).

## Disclaimer

Muqran Technologies is a fictional company created to simulate a realistic enterprise environment.
