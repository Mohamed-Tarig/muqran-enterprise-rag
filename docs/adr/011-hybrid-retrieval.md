# ADR-011 — Hybrid Retrieval, Query Routing, Bilingual Expansion and Reranking

Status: Accepted | Milestone 06

## Context

Dense retrieval (qwen3-embedding 0.6B) finds the evidence in the top 5 for 98% of the QA set. The remaining failures are where embeddings are known to be weak:

- **Exact strings**: document IDs (`OPS-POL-002`), error codes (`E-403`). An employee who names a document should get that document.
- **Cross-lingual evidence**: an English question whose answer is in an Arabic policy (Q107).
- **Near-duplicates and outdated summaries** competing with policies.

## Decision

**Serving mode `auto`:** a query that names an identifier (a hyphenated token with a digit, such as `HR-POL-003` or `E-403`) goes to hybrid search (BM25 + dense, RRF). Every other query goes to dense search only. Query translation and the cross-encoder reranker are implemented and **off**. Every choice below comes from a measurement. Several obvious options made answers worse.

### BM25 as a sparse vector in the same Qdrant collection

- Each point has a dense vector and a BM25 sparse vector (`bm25`). The point stores the term-frequency part (k1 = 1.2, b = 0.75, average length 75 terms, measured with `eval.lexical_stats`). Qdrant applies IDF (`Modifier.IDF`).
- BM25 sees the document ID, title, section trail and chunk text.
- **Bilingual tokenizer**:
  - NFKC.
  - Arabic diacritics and tatweel removed. Alef, ya and ta marbuta unified.
  - Arabic-Indic digits and the Arabic decimal separator converted. Thousands separators removed. Hyphen look-alikes become `-`.
  - Identifiers are kept whole and as parts, and decimals stay one number.
  - Arabic words keep their **surface form** and add conservative stems as extra terms (prefixes such as `وال` and `بال`, a leading `و`/`ف`, suffixes such as `ات` and `ة`). Stemming can add matches but never erases a distinction ("مدينة" and "مدين" share a stem, and their surface forms differ).
- Term IDs use a pinned 32-bit BLAKE2b hash, not Python's per-process `hash()`.
- `LEXICAL_VERSION` (tokenizer, hash, constants) is part of the index generation name (`…-bm25v2`). Any encoder change produces a new generation and a full re-index. Coordinates from two encoders are never mixed.

### One query, the ACL filter in every branch

Dense and BM25 searches are `prefetch` branches of a single Qdrant query fused by Reciprocal Rank Fusion. Every branch, and the fused result, carries the access and active-version filter. The PostgreSQL guard rechecks the fused list. The reranker, when enabled, only reorders authorized candidates. The candidate pool is the same with or without it.

### Readiness covers the serving index

`/ready` fails until the configured collection exists, has the BM25 vector, and contains every version PostgreSQL serves (checked every 30 s). Before this, Qdrant connectivity alone made the API report ready during a backfill while documents were silently missing.

## Results

All runs use the serving collection (`…-bm25v2`), 128 questions. McNemar is on hit@1 against dense.

### QA set

| Retrieval | hit@1 | hit@5 | recall@5 | distractor outranks evidence | p50 | hit@1 vs dense |
|---|---|---|---|---|---|---|
| Dense | 0.864 | 0.982 | 0.974 | 0.10 | 19 ms | — |
| BM25 only | 0.727 | 0.855 | 0.835 | 0.20 | 3 ms | 22/7, p = 0.008 (worse) |
| Hybrid | 0.791 | 0.973 | 0.961 | 0.20 | 18 ms | 14/6, p = 0.12 |
| Hybrid + translation | 0.836 | **0.991** | **0.988** | 0.15 | 363 ms | 8/5, p = 0.58 |
| Dense + reranker | 0.864 | 0.982 | 0.971 | 0.20 | 172 ms | 10/10, p = 1.0 |
| **Auto (serving)** | **0.864** | 0.982 | 0.974 | 0.10 | 18 ms | 0/0 |

Plain hybrid fell from 11 of 12 to 2 of 12 at hit@1 on cross-lingual questions. An English question shares no terms with an Arabic policy, so BM25 returns English documents with overlapping words, and RRF weights them equally. Translating the question restored them (11 of 12 at hit@1, 12 of 12 at hit@5) and gave the best recall, at about 350 ms.

### Known-item lookups (`eval/run_known_item.py`)

There are 93 queries: 31 indexed documents, each with three templates (the bare ID, an English sentence and an Arabic sentence). The scanned form HR-FRM-001 has no text layer and is reported as not indexed rather than as a miss. The test counts documents, because one document's three templates are not independent.

| Retrieval | ID found at rank 1 | documents worse / better than dense | p (documents) |
|---|---|---|---|
| Dense | 35% | — | — |
| Hybrid | 85% | 0 / 19 | 4e-6 |
| **Auto** | **86%** | **0 / 20** | **2e-6** |

### End to end (8B generator, same prompt): the factorial comparison

| Retrieval | Judge correct | Key facts | Abstention | False abstention | Leaks | p50 | vs dense |
|---|---|---|---|---|---|---|---|
| Dense | 0.827 | 0.889 | 1.0 | 0.018 | 0 | 1.7 s | — |
| Hybrid + translation | 0.782 | 0.889 | 1.0 | 0.018 | 0 | 8.5 s* | 5 lost, 0 gained, p = 0.06 |
| **Auto** | **0.818** | 0.889 | 1.0 | 0.018 | 0 | **1.5 s** | 1 lost, 0 gained, p = 1.0 |

\* Inflated by a bug the measurement found. The translation client used a smaller context window than the answer client, and Ollama reloads the model whenever `num_ctx` changes, about 3 s per call. Both now use the same window.

The question auto "lost" (Q117) contains no identifier, so its retrieval is identical to dense. The difference is run-to-run variation of the generator and judge. Its size, one question, is the noise floor of this evaluation.

**Why not hybrid + translation for everything, given its better recall?** With the same prompt, it lost five questions end to end and gained none. Its extra passages from other documents pulled the 8B model away from the key condition (answers marked partially correct), and in one case to the wrong row of a table. Better recall@5 did not produce better answers.

### Reranker: implemented, off

`BAAI/bge-reranker-v2-m3` (multilingual, Apache-2.0, local GPU, `uv sync --extra rerank`) was compared on the same candidate pool. It leaves hit@1 unchanged, adds about 150 ms, and demotes the sources that matter:

- The rate of an outdated distractor outranking evidence doubles (0.10 → 0.20).
- For Q107 (a conflict between two official documents), the authority matrix falls from rank 1 to rank 9, and the procurement policy from 7 to 8. Both leave the six passages the generator sees.

A relevance model rewards the passage that sounds most like the question. An FAQ written as questions and answers sounds more like a question than a policy does, and the reranker knows nothing about authority or currency.

### Targeted failures from M03

| Question | Dense | Auto |
|---|---|---|
| Q019 error code "E-403" | rank 4 | **rank 2** (identifier → hybrid) |
| Q035 ambulance number | rank 3 | rank 3 (no identifier) |
| Q033 parking fines | not in top 10 | not in top 10 (hybrid + translation found it at rank 3, but that mode is off) |
| Q102 outdated FAQ outranks policy | 5 (FAQ at 1) | unchanged. Needs authority in ranking |

### Earlier in this milestone

- One run answered a false-premise question (Q124, paternity leave "for the Dubai office"; there is no Dubai office) once recall improved. Prompt rule 10 now requires a passage that names the place or states that the rule applies to all offices. Abstention is 1.0 in every run above.
- The first ADR draft compared experiment collections that held only active versions, used different translation settings, and changed the prompt and retrieval together. A review caught this. All numbers above come from the serving collection and the serving client settings, with one factor changed at a time.

## Consequences

- Identifier queries cost one extra sparse search (milliseconds). Ordinary questions are unchanged.
- Cross-lingual recall is still dense-only: 11 of 12 at hit@1, 12 of 12 at hit@5. Translation is one setting away (`RETRIEVAL_TRANSLATE=true`) if a larger evaluation shows answers benefit.
- **Rollout**: the BM25 generation is built by the normal backfill (`enqueue_backfill --stale-index`, then the worker). The worker and API read the same settings, so switch the API only after the backfill. `/ready` now refuses traffic while the collection is incomplete. Building a generation while another serves still lacks dual-writes: a document reactivated during the backfill can be missing from the old collection. Mitigation for now is to run the switch in a quiet window. A serving/building split is a follow-up (ADR-008).
- **Residual risks** (see SECURITY.md T12):
  - Qdrant computes IDF over the whole collection before filtering, so restricted and inactive chunks influence term weights and the order of public results.
  - 32-bit term IDs can collide, which merges two terms' postings. For this vocabulary that is rare, and its only effect is ranking noise.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Hybrid for every query | Measured: 5 answers lost, 0 gained against dense |
| Hybrid + translation for every query | Best recall, but no answer improvement, plus a translation call per question |
| PostgreSQL full-text search for the lexical side | A second index with its own ACL filter and fusion in code. Arabic `tsvector` needs a custom configuration |
| Qdrant's server-side BM25 inference | No Arabic normalization (alef forms, ta marbuta, attached prefixes) |
| Weighted RRF instead of translation | Hides the cross-lingual problem. ID lookups still need BM25 at full weight |
| Reranker on by default | Demotes conflicting and current official sources (above) |
| Jina reranker v2 multilingual | Non-commercial licence |
