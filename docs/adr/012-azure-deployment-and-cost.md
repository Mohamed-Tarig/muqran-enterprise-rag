# ADR-012 — Production Deployment on Azure and Cost Model

Status: Proposed (not deployed) | Milestone 07

## Context

The system runs locally as one container image with three roles (API, ingestion worker, one-shot migration), plus PostgreSQL, Qdrant and a model server. Muqran is a Microsoft 365 organisation: identities live in Entra ID, and the source documents live in SharePoint.

The production design must:

- keep the security properties built in milestones 04–05: directory-resolved access, a recheck before release, no secrets in images, and audit;
- meet the load measured in [PERFORMANCE.md](../PERFORMANCE.md): peak 10 concurrent, about 1,000 requests per day;
- fit a cost that is reasonable for 500 employees.

This record describes the target and the choices made. It does not claim the target has been deployed.

## Mapping

| Local component | Azure service | Notes |
|---|---|---|
| API container | **Azure Container Apps** (min 2 replicas) | Same image. Ingress with TLS. Scale on HTTP concurrency. The admission gate's limit is set per replica (see Consequences). |
| Ingestion worker | Container Apps (1 replica), or a **Container Apps Job** on a schedule | Same image, `python -m scripts.run_worker`. Only one active worker per index generation. |
| Migrations | Container Apps Job, run by the release pipeline before the new revision takes traffic | `alembic upgrade head`; expand-then-contract migrations so old and new revisions can run side by side. |
| PostgreSQL 17 | **Azure Database for PostgreSQL Flexible Server** | Private endpoint, Entra authentication, point-in-time restore. Holds directory cache, jobs, audit, feedback. |
| Qdrant | **Qdrant on Container Apps with Azure Files**, or Qdrant Cloud on Azure | See "Vector store" below. |
| Ollama + qwen3:8b | **Azure OpenAI** (a small GPT-class model), with a GPU VM as the fallback | See "Model serving" below. |
| Dev identity script + RS256 keys | **Microsoft Entra ID** | Tokens from Entra; the API validates against the tenant's JWKS (`tid`, `oid`, `scp` = `Knowledge.Ask`); see ADR-010. |
| Local directory sync | **Microsoft Graph** (users, groups, transitive membership) | Same resolver contract; a real directory is the source of truth. |
| `.env`, `secrets/` | **Azure Key Vault**, through Container Apps secret references and managed identity | No secret is in the image or in the repository. |
| Logs, `/metrics` | **Azure Monitor**: Log Analytics plus Managed Prometheus | The existing JSON logs, request ID and stage histograms are kept as they are. |
| Rate limit, body limit | Kept in the app, plus **Azure API Management** in front | APIM adds per-client quotas and stops retry storms at the edge, before they reach a replica. |
| Corpus source | **SharePoint Online** through Graph | Replaces the local `muqran-knowledge-sources` folder; delta queries drive synchronization (ADR-001). |

## Key decisions

### Model serving: Azure OpenAI first, a GPU VM only if needed

The measured workload per request is:

- **1,824 prompt tokens** on average (p95 2,179);
- **45 output tokens** on average (p95 72).

These figures come from `query_audit`, over 1,115 real requests. At 1,000 requests per day, that is about **55 million input tokens and 1.4 million output tokens a month**.

| Option | Monthly cost (order of magnitude) | For | Against |
|---|---|---|---|
| Azure OpenAI, small model, pay per token | Tens of USD (token cost ≈ 55 M × input price + 1.4 M × output price) | No GPU to run; capacity scales with quota; data stays in the tenant's region under Microsoft's enterprise terms | A different model from the one evaluated, so the QA, injection and judge suites must pass again; quota limits (429s) |
| Single GPU VM (T4/A10 class) running the current model | Hundreds of USD if always on | Same model as evaluated; full control | One node is a single point of failure; patching, drivers, idle cost outside office hours |
| Two GPU VMs for availability | Double the above | Survives one failure | Highest cost for a load of ~2 requests per minute on average |

**Decision:** use Azure OpenAI with a small model as the default, behind the same generation interface. Before cut-over, the new model must pass:

- the QA set;
- the known-item set;
- the injection evaluation with controls;
- the LLM judge, with the same thresholds.

A GPU VM stays as the fallback, for the case where policy requires a self-hosted model.

The admission gate stays in front of Azure OpenAI. Its job changes from protecting a GPU to staying within the tokens-per-minute quota, and it returns `Retry-After` instead of passing an upstream 429 through.

Embeddings move the same way: to an Azure OpenAI embedding model. That requires **a new index generation**, built in the background and activated only when its coverage check passes (ADR-008), because vectors from different models cannot be mixed.

### Vector store: keep Qdrant

Azure AI Search would replace Qdrant with a managed service that has built-in hybrid search and security trimming. It was considered and not chosen for this phase:

- The access-control filter is applied inside every prefetch branch of one Qdrant query (ADR-004, ADR-011). This behaviour is tested and evaluated. In AI Search it would have to be rebuilt with security filters and evaluated again.
- The bilingual BM25 tokenizer (Arabic normalization, surface forms plus stems) is our own. It was measured: known-item lookups went from 35% to 86%. AI Search's analyzers would give different results that would need the same evaluation.
- At 32 documents, or even a few thousand, the corpus is small. One Qdrant node with a persistent volume and snapshots is enough.

Moving to AI Search is reasonable when the corpus or the operations burden grows. Because index generations are versioned, it could be run side by side and switched over.

### Network

The design keeps every path inside a private network:

- **Public entry:** only the API is public, through APIM.
- **Private endpoints:** PostgreSQL, Qdrant, Key Vault and Azure OpenAI are reached through private endpoints inside a VNet.
- **Managed identities:** Container Apps use managed identity to reach Key Vault, PostgreSQL and Azure OpenAI, so there are no passwords in configuration.

## Cost model

Prices change, so they are not hard-coded here. The model is:

```
monthly ≈ Container Apps (2 API + 1 worker, small vCPU/memory, always-on)
        + PostgreSQL Flexible Server (Burstable/General Purpose small, + storage, + backup)
        + Qdrant (1 container + Azure Files) or Qdrant Cloud starter
        + Azure OpenAI tokens (≈ 55 M input + 1.4 M output per month at 1,000 req/day)
        + API Management (Basic/Standard v2) + Log Analytics ingestion + Key Vault operations
```

For this workload, model tokens are the smallest of these costs. The cost is dominated by:

- always-on platform services (APIM, database, container minimums);
- a GPU VM, if one is chosen. That alone would exceed everything else combined.

**Before any budget is committed**, these estimates must be priced in the Azure Pricing Calculator for the chosen region. They are as of December 2026, are not quotes, and do not include reserved-capacity discounts.

## Consequences

- **The admission gate is per replica.** With N API replicas, each replica's `MAX_CONCURRENT_GENERATIONS` must be set to its share of the model quota. If the quota must be enforced exactly across replicas, a shared limiter (Redis) is needed.
- **Changing models resets the evidence.** Any new generation or embedding model must pass the full evaluation suite again. This is part of the release checklist, not an option.
- **Ingestion stays a single writer.** Only one worker builds a given index generation (ADR-007). Scaling the API does not scale the worker.
- **Rollback.** Container Apps keeps earlier revisions, and index generations are kept until the next one is accepted. Each can be rolled back on its own.

## Validation plan

Before production traffic:

1. Deploy to a staging environment.
2. Rerun the load test ([PERFORMANCE.md](../PERFORMANCE.md)) against staging with real Entra tokens.
3. Rerun the evaluation suites against the Azure models.
4. Confirm from audit logs that no request returned passages from a group the user is not in.
5. Do a restore drill from PostgreSQL point-in-time restore and from a Qdrant snapshot.
