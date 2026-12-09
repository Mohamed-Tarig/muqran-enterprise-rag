# ADR-008 — Index Generations, Version Activation and Filtered Retrieval

Status: Accepted | Milestone 03

## Context

The pipeline now ends in a vector index. Four questions had to be answered:

1. A new embedding model or chunker produces vectors that are not comparable with the old ones. How do we change either without serving a mix of both?
2. A document can have several indexed versions, and some versions are published before they take effect. Which one is served?
3. PostgreSQL and Qdrant cannot be updated in one transaction. What happens when one write succeeds and the other fails?
4. Where are permissions enforced? ADR-004 decided on pre-filtering; this ADR decides how.

## Decision

### Index generations

- A **generation** is a chunker (name, version, parameters) plus an embedding model plus the contextual-header flag, for example `structure-1.0-1000-200-150__qwen3-embedding-0.6b`.
- **Every generation gets its own Qdrant collection.** A collection never mixes vector spaces or chunking rules.
- `document_versions.index_generation` records which generation a version was indexed with.
- `enqueue_backfill --stale-index` re-queues every version indexed by another generation. This is the same pattern as the stale-parse backfill from milestone 02.
- Chunk IDs are deterministic: `uuid5(version, chunker, chunker version, chunker parameters, index)`. The same ID is the PostgreSQL row key and the Qdrant point ID. Re-running a job overwrites points instead of duplicating them. Chunk rows of different chunker parameters never overwrite each other.

### Source of truth

- PostgreSQL holds chunk text and provenance (`document_chunks`), the ACL (`documents.access_groups`) and the served version (`documents.active_version_id`).
- Qdrant holds vectors plus a **derived copy** of the payload needed for filtering. It can be rebuilt from PostgreSQL.

### Activation

- The **active version** is the newest indexed version whose `effective_from` is empty or in the past.
- A future-effective version is indexed but **not served** until its date. The previous version stays active meanwhile.
- **Order of operations in the worker:**
  1. Upsert points with `is_active=false`, outside any transaction.
  2. Commit to PostgreSQL in one fenced transaction: chunks, the indexed status, the new active version and job completion.
  3. After the commit, sync the document's `is_active` and `access_groups` payload in Qdrant.
- **Failure modes are safe by construction:**
  - A crash before step 2: invisible points, and the job is retried.
  - A failure in step 3: the new version stays invisible and the old one stays served. Nothing becomes visible that PostgreSQL has not approved.
- **The sync re-reads the committed state under a document row lock**, instead of using values captured during the job. Changing the active version takes the same lock. Two workers finishing v2 and v3 therefore cannot interleave so that the slower one re-activates v2.
- **A worker that lost job ownership re-projects the committed state.** It may already have rewritten points with flags from an outdated snapshot.
- `reconcile_index` recomputes every document's active version, re-syncs the payload, and deletes the points of documents that no longer exist in PostgreSQL. The worker runs it every 5 minutes (`--reconcile-interval`), so an idle system still activates a version on its effective date. `scripts/reconcile_index.py` runs it on demand.
- Re-indexing the version that is already active writes `is_active=true` directly, so it never disappears mid-run.

### Authorization in the query (two layers)

- Every vector query carries a filter: `access_groups ∈ user groups AND is_active = true`. Top-k is computed only over permitted chunks.
- Every hit is then **re-checked against PostgreSQL** (`PostgresAccessGuard`): the document exists, is not deleted, is readable by the user, and the hit belongs to the active version. The Qdrant copy may lag behind a revocation, a deletion or a newer activation. The guard makes revocation effective immediately. This is the "recheck evidence before generation" step from ADR-004.
- An empty group list returns nothing. A document with an empty ACL (for example, rows that existed before this migration) is visible to no one until the next sync writes its groups. The system fails closed.
- The evaluation measures leaks against the **corpus catalog**, not the index payload. A wrong ACL in the index therefore shows up as a leak instead of being trusted.

## Alternatives considered

| Alternative | Why not |
|---|---|
| One shared collection, with model and chunker as payload | Vectors from different models are not comparable, and a reindex would serve a mix |
| Delete old-version points on activation | Breaks history questions and future-effective scheduling; a deletion bug cannot be undone |
| Query-time filter `version_id IN (active ids from PostgreSQL)` | Correct and simple, but the filter grows with the corpus, and every query needs a database round trip |
| Post-filtering results by ACL | Returns fewer than k results, and the scores of restricted chunks still affect ranking |
| Outbox table for Qdrant writes | Stronger guarantees, but the reconcile job gives the same end state at this scale with less machinery |

## Consequences and trade-offs

- Changing the model means re-embedding everything into a new collection, then deleting the old one.
- Today the worker writes into the generation in the settings, and retrieval reads from the same one. A real blue/green switch needs a separate *serving* generation setting, so a new collection can be filled while the old one serves. This is not implemented yet.
- Between a post-commit sync failure and the next reconcile, users see the **previous** version. This is stale but never unauthorized, and the reconcile interval bounds the window.
- Jobs do not pin the index generation they target. During a rolling deploy, a worker running the old settings could complete a job meant for the new generation. One worker version at a time is assumed until the generation is stored on the job (a Codex review finding, deferred).
- `reconcile_index` locks every document row. That is fine for hundreds of documents. At larger scale it should process documents in batches.
