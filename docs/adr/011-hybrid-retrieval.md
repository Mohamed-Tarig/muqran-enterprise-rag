# ADR-011 — Hybrid Retrieval, Bilingual Query Expansion and Reranking

Status: Accepted | Milestone 06

## Context

Dense retrieval (qwen3-embedding 0.6B) finds the evidence in the top 5 for 98% of the QA set. The failures that remain are concentrated in places embeddings are known to be weak:

- **Exact strings**: document IDs (`OPS-POL-002`), error codes (`E-403`), phone numbers. An employee who names a document should get that document.
- **Cross-lingual evidence**: an English question whose answer is in an Arabic policy. Q107 ("Who approves a SAR 70,000 contract?") never retrieved the Arabic procurement policy, so the conflict with the authority matrix could not be seen.
- **Near-duplicates and outdated summaries**: an FAQ that paraphrases a policy competes with it.

## Decision

### BM25 as a sparse vector in the same Qdrant collection

- Each point carries a dense vector and a BM25 sparse vector (`bm25`). The sparse vector holds the term-frequency part (k1 = 1.2, b = 0.75). Qdrant applies IDF over the collection (`Modifier.IDF`).
- BM25 sees the document ID, the title and section trail, and the chunk text. An ID query matches the document exactly.
- Tokenization is bilingual. It applies NFKC, removes Arabic diacritics and tatweel, unifies alef and ya and ta marbuta, converts Arabic-Indic digits and removes thousands separators. It applies light Arabic prefix and suffix stripping (`وال`, `بال`, `ات`, `ة`), light English plural stripping, and removes stopwords in both languages. Identifiers are kept whole and also split into parts.
- Term indices come from a pinned hash (BLAKE2b, 32 bits), not Python's per-process `hash()`.
- Adding the sparse vector changes the collection schema, so it is a new **index generation** (`…-bm25`). It is built by the normal backfill (`enqueue_backfill --stale-index` and the worker), not by a migration of the live collection.

### Fusion inside one query, with the ACL inside every search

The dense and BM25 searches are `prefetch` branches of a single Qdrant query, fused by Reciprocal Rank Fusion. **Each branch carries the access filter**, so fusion only ever ranks chunks the user may read. The PostgreSQL guard then rechecks the fused list, as before.

### Bilingual query expansion

The question is translated into the other language by the answer model (a short JSON call, cached). Dense and BM25 searches run for both versions: four prefetch branches, one fusion. The translation only shapes the search. The answer model and the reranker see the original question. A failed translation degrades to the original query alone and is retried on the next request.

### Reranking: implemented, off by default

A cross-encoder (`BAAI/bge-reranker-v2-m3`, multilingual, Apache-2.0, local GPU) can reorder the top 20 authorized candidates. It is an optional dependency (`uv sync --extra rerank`) and disabled by default (see Results).

## Results

Same 128 questions, same metrics, McNemar on hit@1 against dense:

| Retrieval | hit@1 | hit@5 | recall@5 | MRR@10 | cross-lingual hit@1 | p50 |
|---|---|---|---|---|---|---|
| Dense (M03) | 0.864 | 0.982 | 0.974 | 0.912 | 11/12 | 17 ms |
| BM25 only | 0.745 | 0.855 | 0.835 | 0.795 | 2/12 | 3 ms |
| Hybrid | 0.809 | 0.973 | 0.965 | 0.884 | 3/12 | 19 ms |
| Dense + rerank | 0.864 | 0.982 | 0.971 | 0.922 | 9/12 | 175 ms |
| **Hybrid + translation** | 0.855 | **0.991** | **0.983** | 0.917 | **12/12** | 370 ms |
| Hybrid + translation + rerank | 0.864 | 0.982 | 0.971 | 0.922 | 9/12 | 530 ms |

None of the QA-set differences in hit@1 is significant (p ≥ 0.24). The QA set has almost no ID lookups, so known-item retrieval was measured separately (`eval/run_known_item.py`). There are 96 queries: every document's ID, bare, in an English sentence and in an Arabic sentence.

| Retrieval | ID query found at rank 1 | vs dense |
|---|---|---|
| Dense | 34% | — |
| Hybrid | 81% | 45 gained, 0 lost, p < 1e-13 |
| Hybrid + translation | 83% | 47 gained, 0 lost, p < 1e-13 |

Targeted failures from the M03 analysis:

| Question | Dense rank | Hybrid + translation rank |
|---|---|---|
| Q019 error code "E-403" | 4 | **1** |
| Q033 parking fines | not in top 10 | **3** |
| Q107 conflict (Arabic procurement policy for an English question) | 1 of 2 documents in top 5 | **both in top 5** |
| Q102 outdated FAQ outranks policy | 5 (FAQ at 1) | 5 (FAQ at 1): unchanged |

### Why BM25 alone made things worse first

Plain hybrid lowered hit@1 from 0.864 to 0.809. In cross-lingual questions it fell from 11 of 12 to 3 of 12. An English question shares no terms with an Arabic policy, so BM25 returns English documents that share words. RRF gives them equal weight against the dense ranking. Translation fixed this: BM25 searches in both languages, and cross-lingual reached 12/12.

### Why the reranker is off

It slightly improves direct and table questions, but in this corpus it demotes the sources that matter most:

- Q107: the procurement policy fell from rank 1 to rank 8, so the conflict disappeared from the context again.
- The rate of an outdated distractor outranking evidence doubled (0.1 → 0.2). Stale-source hit@1 fell 2 → 0, and version updates fell 4 → 3.

A relevance model does not know that a policy outranks an FAQ, or that a document was superseded. It rewards the passage that sounds most like the question. Turning it on would need authority and currency features in the ranking, and a larger evaluation than 110 questions. It also adds about 160 ms and a 2 GB dependency.

### End-to-end answers

With the new retrieval (and one prompt rule, below), on the 8B generator:

| | M05 (dense) | M06 (hybrid + translation) |
|---|---|---|
| Judge correct | 0.809 | 0.800 |
| Key-fact accuracy | 0.877 | 0.889 |
| Abstention accuracy | 1.0 | 1.0 |
| False abstention | 0.027 | 0.009 |
| Leaks, unauthorized citations | 0, 0 | 0, 0 |
| Latency p50 | 1.5 s | 2.2 s |

McNemar on judge correctness: 5 lost, 4 gained, p = 1.0. Better retrieval did not translate into significantly better answers. Q107 now has both documents in context and is still answered wrongly. Q106 and Q048 misread an Arabic table row (28 days for G3 instead of 25). **The bottleneck has moved from retrieval to generation**: reading numeric ranges in tables.

The first M06 run answered one unanswerable question. Q124 asks about paternity leave "for the Dubai office", and the company has no Dubai office. With the paternity rule now retrieved, the model answered with it. A prompt rule was added: when the question names a place, entity or group that no passage mentions, answer `insufficient_evidence`. Abstention returned to 1.0, with no extra false abstentions.

## Consequences

- Answers are about 0.5–0.7 s slower (one short translation call on the answer model, inside the same GPU slot). `RETRIEVAL_TRANSLATE=false` removes it and keeps BM25. That still costs cross-lingual quality, because hybrid without translation is worse than dense on cross-lingual questions. The production trade-off is "dense only" vs "hybrid + translation". Plain hybrid is not a good option.
- The index needs a rebuild to add BM25 (a new generation). Today the worker and API read the same settings, so the API must switch to the new generation only after the backfill completes. That is the serving-vs-indexing split noted in ADR-008.
- BM25 statistics (IDF) are computed per collection by Qdrant. Average length is a fixed estimate (150 tokens), which is reasonable because chunk size is bounded.
- Translation sends the question to the local answer model. No data leaves the machine. A prompt injection in the question can only change what is searched, and every search is filtered by the user's groups.

## Alternatives considered

| Alternative | Why not |
|---|---|
| PostgreSQL full-text search for the lexical side | A second index with its own ACL filter, and fusion in application code. Arabic support in `tsvector` needs a custom configuration. Keeping both searches in one Qdrant query keeps one filter and one consistency model |
| Qdrant's server-side BM25 inference | Its tokenizer does not do the Arabic normalization this corpus needs (alef forms, ta marbuta, attached prefixes) |
| Weighted fusion (dense weighted above BM25) | Would hide the cross-lingual problem rather than fix it. Translation fixes the cause, and ID lookups still need BM25 at full weight |
| Reranker on by default | Measured to demote conflicting and current official sources (above) |
| Jina reranker v2 multilingual | Non-commercial licence |
