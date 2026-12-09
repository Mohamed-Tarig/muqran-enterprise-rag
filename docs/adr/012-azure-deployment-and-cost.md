# ADR-012 — Production Deployment on Azure and Cost Model

Status: Proposed (not deployed) | Milestone 07

## Context

The system runs locally as one container image with three roles (API, ingestion worker, one-shot migration), plus PostgreSQL, Qdrant and a model server. Muqran is a Microsoft 365 organisation: identities live in Entra ID, and the source documents live in SharePoint.

The production design must:

- keep the security properties built in milestones 04–05: directory-resolved access, a recheck before release, no secrets in images, and audit;
- meet the load measured in [PERFORMANCE.md](../PERFORMANCE.md): peak 10 concurrent, about 1,000 requests per day;
- fit a cost that is reasonable for 500 employees.

This record describes the target and the choices made. It does not claim the target has been deployed. The image is the same, but several adapters must be built first (see "Release prerequisites").

## Mapping

| Local component | Azure service | Notes |
|---|---|---|
| API container | **Azure Container Apps** (min 2 replicas, *internal* ingress only) | Same image, after the adapters in "Release prerequisites". Reachable only through APIM (see Network). Scaling limits and the model budget are in "Admission across replicas". |
| Ingestion worker | Container Apps (exactly 1 replica), or a scheduled **Container Apps Job** running `python -m scripts.run_worker --drain` | The default command polls forever, so a scheduled job must use `--drain` (process what is queued, then exit). Job parallelism 1 and replica-completion 1, plus a PostgreSQL advisory lock, keep one worker across overlapping schedules and rollouts. |
| Migrations | Container Apps Job, run by the release pipeline before the new revision takes traffic | `alembic upgrade head`; expand-then-contract migrations so old and new revisions can run side by side. |
| PostgreSQL 17 | **Azure Database for PostgreSQL Flexible Server** | Private endpoint, Entra authentication, point-in-time restore. Holds directory cache, jobs, audit, feedback. |
| Qdrant | **Qdrant Cloud (hybrid/private) on Azure**, or Qdrant on an AKS node pool or VM with a **managed disk** | Not on Azure Files: Qdrant needs block storage with a POSIX filesystem, and Container Apps mounts Azure Files over SMB/NFS. See "Vector store". |
| Ollama + qwen3:8b | **Azure OpenAI** (a small GPT-class model), with a GPU VM as the fallback | See "Model serving" below. |
| Dev identity script + RS256 keys | **Microsoft Entra ID** | Tokens from Entra; the API validates against the tenant's JWKS (`tid`, `oid`, `scp` = `Knowledge.Ask`); see ADR-010. |
| Local directory sync | **Microsoft Graph** (users, groups, transitive membership) | Same resolver contract; a real directory is the source of truth. |
| `.env`, `secrets/` | **Azure Key Vault**, through Container Apps secret references and managed identity | No secret is in the image or in the repository. |
| Logs, `/metrics` | **Azure Monitor**: Log Analytics plus Managed Prometheus | The existing JSON logs, request ID and stage histograms are kept as they are. |
| Rate limit, body limit | Kept in the app, plus **Azure API Management** in front | APIM adds per-client quotas and stops retry storms at the edge, before they reach a replica. |
| Corpus source | **SharePoint Online** through Graph | Replaces the local `muqran-knowledge-sources` folder; delta queries drive synchronization (ADR-001). |
| Local artifact store (`data/`) | **Azure Blob Storage** (private endpoint, managed identity) | Raw and parsed artifacts must survive revisions and be shared by every worker execution; a container's disk does neither. Needs a Blob implementation of the artifact store interface (ADR-003). Included in backups and the restore drill. |

## Key decisions

### Model serving: Azure OpenAI first, a GPU VM only if needed

The measured workload per request is:

- **1,824 prompt tokens** on average (p95 2,179);
- **45 output tokens** on average (p95 72).

These figures come from `query_audit`, over 1,115 real requests. At 1,000 requests per day, that is about **55 million input tokens and 1.4 million output tokens a month**.

| Option | Monthly cost (order of magnitude) | For | Against |
|---|---|---|---|
| Azure OpenAI, small model, pay per token | Tens of USD (token cost ≈ 55 M × input price + 1.4 M × output price) | No GPU to run; capacity scales with quota; with a regional deployment, prompts are processed in the chosen region under Microsoft's enterprise terms | A different model from the one evaluated, so the QA, injection and judge suites must pass again; quota limits (429s) |
| Single GPU VM (T4/A10 class) running the current model | Hundreds of USD if always on | Same model as evaluated; full control | One node is a single point of failure; patching, drivers, idle cost outside office hours |
| Two GPU VMs for availability | Double the above | Survives one failure | Highest cost for a load of ~2 requests per minute on average |

**Decision:** use Azure OpenAI with a small model as the default, behind the same generation interface. The deployment is a **regional (Standard) deployment in an approved region**, not a Global or Data Zone deployment, because those may process prompts in other regions. The approved region, the exact chat and embedding model versions available there, and their prices must be fixed before cut-over. The claim "data stays in the region" holds only for that deployment type. Before cut-over, the new model must pass:

- the QA set;
- the known-item set;
- the injection evaluation with controls;
- the LLM judge, with the same thresholds.

A GPU VM stays as the fallback, for the case where policy requires a self-hosted model.

### Admission across replicas

Locally, one process owns the GPU and its gate counts concurrent generations. On Azure that is not enough:

- **Replica counts change.** Autoscaling and overlapping revisions during a rollout change how many gates exist. A fixed per-replica limit multiplies with the replica count.
- **Concurrency is the wrong unit.** Azure OpenAI enforces requests per minute and *estimated* tokens per minute per deployment. A concurrency limit cannot enforce either.

So the design is:

1. **A shared budget per model deployment** (Azure Cache for Redis): a token bucket for requests and one for estimated tokens. The estimate is the prompt size plus `max_tokens`, and it is corrected with the actual usage afterwards. Every replica and every revision draws from the same buckets.
2. **The local gate stays**, bounded, as protection for the replica's own memory and threads, not as the model budget.
3. **Upstream throttling is translated.** A 429 from Azure OpenAI becomes our 503 with `Retry-After` taken from the upstream retry headers. It never retries in a tight loop.

Until the shared budget exists, the API runs with a fixed replica count (min = max) and a per-replica limit of quota ÷ replicas, with headroom for the overlap during a rollout.

Embeddings move the same way: to an Azure OpenAI embedding model. That requires **a new index generation**, because vectors from different models cannot be mixed. Today this cannot be done as a live blue/green switch (ADR-008, Consequences):

- The worker writes into the generation in its settings, and the API reads from the generation in *its* settings.
- Jobs do not record which generation they target.

The cut-over therefore needs, first:

1. **A separate serving-generation setting** for the API, and a target generation stored on every job.
2. **Build, then validate, then switch.** The worker builds and validates the new collection while the API keeps serving the old one. Only after the coverage check passes (`/ready` on a canary revision) does traffic move.
3. **Keep the old generation current during the rollback window.** Until it ends, the worker dual-writes new document versions into both generations. Rolling back is then a setting change, not a rebuild.

### Vector store: keep Qdrant

Azure AI Search would replace Qdrant with a managed service that has built-in hybrid search and security trimming. It was considered and not chosen for this phase:

- The access-control filter is applied inside every prefetch branch of one Qdrant query (ADR-004, ADR-011). This behaviour is tested and evaluated. In AI Search it would have to be rebuilt with security filters and evaluated again.
- The bilingual BM25 tokenizer (Arabic normalization, surface forms plus stems) is our own. It was measured: known-item lookups went from 35% to 86%. AI Search's analyzers would give different results that would need the same evaluation.
- At 32 documents, or even a few thousand, the corpus is small. One Qdrant node with a persistent volume and snapshots is enough.

Moving to AI Search is reasonable when the corpus or the operations burden grows. Because index generations are versioned, it could be run side by side and switched over.

### Network

The only public entry point is API Management. Nothing can call the backend around it.

- **APIM tier.** Standard v2 or Premium v2, with outbound VNet integration. Basic v2 cannot reach a private backend, so it is not an option even though it is cheaper.
- **Backend ingress.** The Container Apps environment is VNet-integrated with **internal ingress only**, resolved through private DNS. There is no public FQDN to bypass APIM with.
- **Routes.** APIM publishes an allowlist: `/v1/ask`, `/v1/feedback`, `/v1/me`. `/metrics`, `/ready` and `/health` are reachable only inside the VNet, for probes and Prometheus.
- **Quotas.** Per-client quotas are keyed on the caller's validated Entra identity (`oid` from the token), not on IP addresses.
- **Private endpoints.** PostgreSQL, Qdrant, Blob Storage, Key Vault and Azure OpenAI are reached through private endpoints.
- **Outbound.** The API and worker need outbound access to Entra ID (JWKS and token endpoints) and Microsoft Graph. This goes through a NAT gateway or firewall with an allowlist. No other outbound traffic is needed.
- **Managed identities.** Container Apps use managed identity for Key Vault, Blob Storage, PostgreSQL and Azure OpenAI, so there are no passwords in configuration.
- **Database roles.** Each runtime role gets its own least-privilege login:
  - the **migration** job owns the schema;
  - the **API** can read the directory and documents, and only insert into audit and feedback;
  - the **worker** can write documents and jobs.
  
  Locally, all three share one bootstrap user (see DEPLOYMENT.md). That is acceptable only on a developer machine.

### Release prerequisites

These are code changes the current image needs before it can serve on Azure. They are separate from the infrastructure.

1. **Azure OpenAI adapters** for chat and embeddings, behind the existing generation and embedding interfaces. The service factory currently constructs Ollama clients directly.
2. **Entra token validation.** The API currently verifies tokens with a static PEM key. It needs tenant-aware JWKS validation with key rotation, and directory mapping by `oid` through Graph (ADR-010 describes the design).
3. **Managed-identity database authentication.** An Entra access token is used as the PostgreSQL password and refreshed before it expires, using the engine's connect hook. Today the engine uses a static password.
4. **A Blob Storage artifact store.**
5. **The shared model budget** described in "Admission across replicas".
6. **A real token source for staging load tests.** The load tool currently signs its own tokens with the development key. Staging needs client-credential tokens for dedicated test users instead.
7. **Index generation pinning** on jobs, and a separate serving-generation setting (see "Model serving").

## Cost model

Prices change, so they are not hard-coded here. The model is:

```
monthly ≈ Container Apps (2 API + 1 worker, small vCPU/memory, always-on)
        + PostgreSQL Flexible Server (Burstable/General Purpose small, + storage, + backup)
        + Qdrant Cloud (or a small VM / AKS node with a managed disk) + Blob Storage for artifacts
        + Azure OpenAI tokens (≈ 55 M input + 1.4 M output per month at 1,000 req/day)
        + API Management (Standard v2: needed for the private backend) + Azure Cache for Redis (shared model budget)
        + Log Analytics ingestion + Key Vault operations + NAT gateway
```

For this workload, model tokens are the smallest of these costs. The cost is dominated by:

- always-on platform services (APIM, database, container minimums);
- a GPU VM, if one is chosen. That alone would exceed everything else combined.

**Before any budget is committed**, these estimates must be priced in the Azure Pricing Calculator for the chosen region. They are as of December 2026, are not quotes, and do not include reserved-capacity discounts.

## Consequences

- **The model budget becomes shared state.** A Redis outage must fail closed: reject with a 503, not run without a budget. That makes Redis part of the availability path.
- **Changing models resets the evidence.** Any new generation or embedding model must pass the full evaluation suite again. This is part of the release checklist, not an option.
- **Ingestion stays a single writer.** Only one worker builds a given index generation (ADR-007). Scaling the API does not scale the worker.
- **Rollback.** Code rolls back through Container Apps revisions. Data rolls back by switching the serving generation, which works only while the previous generation is still dual-written (see "Model serving"). After that window, rolling back the index means rebuilding it.

## Validation plan

Before production traffic:

1. Deploy to a staging environment.
2. Rerun the load test ([PERFORMANCE.md](../PERFORMANCE.md)) against staging with real Entra tokens, through APIM, including the mixed retry-storm scenario. Confirm the backend has no public address.
3. Rerun the evaluation suites against the Azure models.
4. Confirm from audit logs that no request returned passages from a group the user is not in.
5. Do a restore drill from PostgreSQL point-in-time restore, a Qdrant snapshot and Blob Storage, and check they agree with each other (the reconcile job reports zero orphans).
