# Retrieval: Chunking, Embeddings, Indexing and Evaluation

Milestone 03 adds the first half of the query path: parsed documents are chunked, embedded, indexed in Qdrant and searched with permission filters. Retrieval is measured on the 128-question evaluation set. Design decisions are in [ADR-008](adr/008-index-generations-and-activation.md).

## Pipeline

```mermaid
flowchart LR
    P[Parsed artifact] --> C[Structure-aware chunker]
    C --> E[Embedder<br/>Ollama, qwen3-embedding 0.6B]
    E --> Q[(Qdrant collection<br/>one per generation)]
    C --> PG[(document_chunks<br/>PostgreSQL)]
    PG -.activation, ACL.-> Q
    U[User question + groups] --> R[DenseRetriever]
    R -->|filter: access_groups ∩ user groups, is_active| Q
```

| Component | Module | Notes |
|---|---|---|
| Chunkers | `app/chunking/` | `structure` 1.0 (default) and `recursive` 1.0 (baseline) |
| Embeddings | `app/embeddings/` | Ollama `/api/embed`; per-model query and document prompts |
| Index | `app/indexing/` | Generations, deterministic point IDs, activation, reconcile |
| Retrieval | `app/retrieval/` | Dense search with ACL and activation filters, plus a PostgreSQL guard |
| Evaluation | `eval/run_retrieval.py`, `eval/compare_retrieval.py` | Evidence-span metrics, McNemar test |

## Structure-aware chunking

1. **Tables split by a page break are rejoined.** A PDF table that crosses a page comes out of the parser as two table blocks, and the second has no header. The chunker merges adjacent tables in the same section that have the same column count, and drops a repeated header.
2. **Chunks follow sections.** Blocks are grouped by heading path and packed up to 1,000 characters. A section under 200 characters is merged with a sibling under the same parent.
3. **Large tables are split by rows, and the header is repeated in every slice.** No row loses the meaning of its columns.
4. **Long paragraphs are split at sentence boundaries.** The separator stays attached, so a period at a chunk boundary is kept.
5. **Contextual header (optional).** The embedded text is prefixed with `title + section trail`. The stored chunk text stays unchanged.

## Operations

```bash
# Index everything that is parsed but not yet indexed
uv run python -m scripts.enqueue_backfill --target indexed
uv run python -m scripts.run_worker --drain

# After changing the embedding model or chunker settings (new generation)
uv run python -m scripts.enqueue_backfill --stale-index
uv run python -m scripts.run_worker --drain

# Periodically: activate versions whose effective date arrived, repair drift
uv run python -m scripts.reconcile_index

# Evaluate the serving pipeline (auto routing, ADR-011)
uv run python -m eval.run_retrieval --lexical --mode auto --label production
uv run python -m eval.run_known_item                        # ID lookups
uv run python -m eval.lexical_stats                         # BM25 average length

# Experiment: build an alternative generation into an exp__ collection
uv run python -m eval.run_retrieval --build --prefix exp \
    --chunker recursive --model bge-m3 --no-context --max-chars 400 --label my-run
uv run python -m eval.compare_retrieval --baseline production my-run
```

## Two layers of authorization

1. **Qdrant filter** (`access_groups`, `is_active`). It keeps top-k correct: only permitted, active chunks compete for the k slots.
2. **PostgreSQL guard** (`PostgresAccessGuard`). It re-checks every hit against the source of truth before it is returned: the document exists, is not deleted, is readable by the user's groups, and the hit belongs to the active version. Qdrant's copy can lag, for example a revoked group before the next sync. The guard makes revocation effective immediately. A new grant takes effect after the sync, so both directions fail closed. The retriever fetches 2 × k candidates when the guard is on, so a lagging copy does not shrink results.

## Metrics

- **Scored questions:** 110, the answerable ones. The two `version_history` questions cite superseded versions that the serving index hides on purpose, so they are excluded. The OCR question is counted, and fails.
- **hit@k:** the top k results contain at least one evidence span. **recall@k:** the fraction of evidence spans found, which matters for multi-part questions. **MRR@10:** mean reciprocal rank of the first evidence chunk.
- **leaks:** retrieved chunks the asking user may not read. ACL comes from the corpus catalog, not from the index.
- **Version pinning:** evidence only counts from the version that is correct at the question's `as_of` date, computed from the catalog. A superseded version that happens to contain the same sentence earns no credit.
- **distractor_outranks_evidence:** out of 20 questions that have a stale, superseded or restricted distractor, the share where the distractor ranks above the evidence.
- **context_chars@5:** the characters a top-5 context would send to the LLM. It is a proxy for token cost.

## Experiment results (2026-12-09)

These runs use 31 active documents. Baseline: structure-aware chunking, contextual header, bge-m3. The last two columns count questions only the baseline answered at rank 1 versus only the other run, with exact McNemar p-values. The first test counts questions. The second counts **evidence families**: questions that share their evidence (the same fact asked in English and Arabic, for example) count as one observation, because their outcomes are correlated.

| Run | hit@1 | hit@5 | recall@5 | MRR@10 | distractor wins | leaks | context chars@5 | questions b/c, p | families b/c, p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| structure + header, bge-m3 (baseline) | 0.782 | 0.955 | 0.952 | 0.857 | 0.20 | 0 | 2,409 | — | — |
| structure, no header, bge-m3 | 0.782 | 0.964 | 0.956 | 0.854 | 0.20 | 0 | 2,475 | 5/5, p=1.00 | 5/5, p=1.00 |
| recursive 1000, bge-m3 | 0.746 | 0.964 | 0.956 | 0.833 | 0.15 | 0 | 4,285 | 14/10, p=0.54 | 14/10, p=0.54 |
| recursive 400, bge-m3 | 0.691 | 0.936 | 0.930 | 0.799 | 0.25 | 0 | 1,594 | 14/4, p=0.031 | 13/4, p=0.049 |
| structure + header, embeddinggemma | 0.827 | 0.982 | 0.974 | 0.895 | 0.15 | 0 | 2,305 | 2/7, p=0.18 | 2/7, p=0.18 |
| structure, no header, qwen3-embedding 0.6B | 0.846 | 0.982 | 0.971 | 0.901 | 0.10 | 0 | 2,289 | 6/13, p=0.17 | 6/12, p=0.24 |
| **structure + header, qwen3-embedding 0.6B (production)** | **0.864** | **0.982** | **0.974** | **0.912** | **0.10** | **0** | 2,316 | 4/13, p=0.049 | 4/12, p=0.077 |

Query latency (embedding plus filtered search plus the PostgreSQL guard) was 14–18 ms p50 in every run.

The production generation, rebuilt by the worker through `--stale-index`, reproduces the experiment run exactly.

### What the numbers say

- **Chunking.** Recursive chunks of 1,000 characters reach the same recall but send **78% more text** to the LLM (4,285 vs 2,409 characters). At a comparable context budget (recursive 400), structure-aware chunking is better at rank 1 (p=0.031 by question, p=0.049 by family). This is the most robust result in the table.
- **Contextual header.** No measurable effect on this corpus (5 vs 5 discordant questions). The documents are short, and titles rarely carry information the chunk lacks. It stays on because it costs nothing at query time, and it may matter on longer documents.
- **Embedding model.** qwen3-embedding 0.6B is best on every metric, especially Arabic (hit@1 0.98 vs 0.91) and cross-lingual (0.92 vs 0.75). Against bge-m3, the question-level test gives p=0.049, but the family-level test gives p=0.077, and with seven comparisons neither survives a multiple-comparison correction. The choice is reasonable but **not proven**. More, and more independent, questions are needed.
- **Permissions.** Zero leaks in every run, including the 10 restricted questions.
- **Latency.** Embedding the query, the filtered search and the PostgreSQL guard take about 17 ms p50 and about 31 ms p95, well under the 1-second target.

### Remaining failure modes (production run)

| Pattern | Example | Likely fix |
|---|---|---|
| Stale secondary source outranks policy | Q102 carry-over: FAQ (5 days) at rank 1, policy at rank 5 | Unchanged by M06. A reranker made it worse; needs authority in ranking |
| Near-duplicate content in another document | Q011, Q015: the handbook paraphrases the security guide | Q015 3 → 2 with hybrid; Q011 unchanged |
| Exact identifiers and numbers | Q019 "E-403", Q035 ambulance number | Q019 4 → 2 with auto routing (M06). Q035 unchanged (a phone number is not routed) |
| Answer outside the top 10 | Q033 parking fines | Rank 3 with hybrid + translation, which is off by default (ADR-011) |
| No text layer | Q128 (scanned form) | OCR, out of scope |

## Hybrid retrieval (Milestone 06)

The index now carries a BM25 sparse vector next to the dense one (bilingual tokenizer, Arabic normalization). Serving uses **`auto` routing**: a query that names an identifier (`HR-POL-003`, `E-403`) goes to hybrid search (BM25 + dense fused by RRF in one Qdrant query, with the ACL filter in every branch). Every other query goes to dense search. Full design and numbers are in [ADR-011](adr/011-hybrid-retrieval.md).

| | Dense (M03) | Auto (M06) |
|---|---|---|
| QA set hit@1 / hit@5 / recall@5 | 0.864 / 0.982 / 0.974 | 0.864 / 0.982 / 0.974 |
| Document ID named in the query, rank 1 (93 queries, 31 documents) | 35% | **86%** (20 documents better, 0 worse, p = 2e-6) |
| End-to-end judge correct (8B) | 0.827 | 0.818 (1 question, noise) |
| Leaks | 0 | 0 |
| Latency p50 (retrieval) | 19 ms | 18 ms |

Hybrid for every query was worse end to end. Hybrid with query translation had the best recall@5 (0.988) but no better answers. A cross-encoder reranker demoted official and conflicting sources. All three are implemented, measured and switched off.

### Limitations of this evaluation

- 110 scored questions over 31 short documents: retrieval is close to the ceiling, and one question is 0.9 points.
- The questions were written by the person who wrote the documents, so the wording is closer to the documents than real user queries would be.
- Latency was measured on a single workstation (RTX 3060) with one client.
