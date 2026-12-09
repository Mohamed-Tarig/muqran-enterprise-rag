# Performance and Capacity

This document covers what the system can serve on the reference machine, how
that was measured, and how it compares with the targets in
[PROJECT_SCOPE.md](PROJECT_SCOPE.md).

All numbers come from `eval/load/run_load.py`. The raw results are in
`eval/results/load_*.json`.

## Reference machine and configuration

| Item | Value |
|---|---|
| GPU | RTX 3060, 12 GB |
| Host | WSL2, 12 GB RAM |
| Generation model | qwen3:8b on Ollama, `OLLAMA_NUM_PARALLEL=2` |
| Embedding model | qwen3-embedding:0.6b on the same Ollama |
| Retrieval | `RETRIEVAL_MODE=auto`: dense, plus hybrid only for identifier queries |
| Admission | `MAX_CONCURRENT_GENERATIONS=2`, `GENERATION_MAX_WAITING=8` |
| Index | 32 documents, structure-aware chunks, dense + BM25 vectors in Qdrant |

## Method

The load generator runs closed-loop virtual users:

- Each user signs in as its own directory user (`loadtest.01`–`20`), so the per-user rate limit is not the bottleneck being measured.
- Each user sends a question from the QA set, waits for the answer, then sends the next.
- A rejected request (`503` with `Retry-After`) waits for the time the server asked before retrying. This is the behaviour the API contract asks of clients. The storm runs turn this off.
- Each concurrency level runs for 90 seconds against a warm model.
- During each run, `nvidia-smi` is sampled for GPU memory and utilisation.
- Before and after each run, the server's `muqran_stage_seconds` histogram is read from `/metrics`, giving the time per pipeline stage under load.

Latency is end-to-end, measured by the client: from sending the request to having the full JSON answer.

## Results

### Throughput and latency against concurrency

| Concurrent users | Answers/min | p50 | p95 | p99 | Rejected |
|---|---|---|---|---|---|
| 1 | 32.9 | 1.7 s | 2.6 s | 9.6 s | 0% |
| 2 | 50.9 | 2.3 s | 3.7 s | 4.6 s | 0% |
| 4 | 53.5 | 4.5 s | 6.0 s | 7.5 s | 0% |
| 8 | 56.7 | 8.1 s | 10.7 s | 11.5 s | 0% |
| **10 (target peak)** | **56.2** | **10.4 s** | **13.2 s** | **14.2 s** | **0%** |
| 12 | 54.8 | 11.0 s | 12.6 s | 13.6 s | 28% |
| 16 | 56.0 | 10.6 s | 12.3 s | 12.7 s | 54% |

Throughput reaches its limit at about **55 answers per minute**, from two users upward. Beyond that point, extra users add waiting time, not answers.

The single p99 of 9.6 s at one user is one long generation. It is not caused by queueing.

The p95 stops growing after 10 users because the admission gate caps the queue at 2 running plus 8 waiting. Requests beyond that are rejected straight away instead of waiting. Answered requests therefore never wait behind more than eight others.

### Where the time goes at peak (10 users)

| Stage (server mean) | Time |
|---|---|
| Retrieval (embedding + Qdrant + ACL filter) | 44 ms |
| Generation (model call) | 2.1 s |
| Total inside the server | 10.1 s |

About 8 of the 10 seconds is waiting for a generation slot. The model call itself still takes about 2 s.

Retrieval is two orders of magnitude below its 1 s target. The single GPU is the constraint, not the database, the vector store or the API.

### Generation slots: 1 vs 2

| Slots | Users | Answers/min | p95 |
|---|---|---|---|
| 1 | 2 | 40.4 | 3.9 s |
| 1 | 4 | 42.5 | 7.1 s |
| 2 | 2 | 50.9 | 3.7 s |
| 2 | 4 | 53.5 | 6.0 s |

Two parallel sequences on the GPU give about **27% more throughput** than one, and lower p95 as well. The GPU has idle time between one sequence's steps that a second sequence fills.

More than two slots was not tried with this model on 12 GB. Each extra slot needs its own KV cache, and the measured peak of ~8.3 GB leaves little room.

The setting stays at 2, matching `OLLAMA_NUM_PARALLEL=2`. A gate wider than Ollama's own parallelism would only move the queue from the API, where it is bounded and observable, into Ollama, where it is neither.

### Burst

Thirty requests were sent at the same instant:

| Outcome | Count | Time |
|---|---|---|
| Answered | 10 | all within 11.7 s |
| Rejected with `503` + `Retry-After` | 20 | slowest rejection 166 ms |

The gate admits exactly its capacity (2 running plus 8 waiting) and tells the rest straight away. A rejected client knows within a fifth of a second that it should come back, instead of holding a connection until a timeout.

### Retry storm (misbehaving clients)

Clients that ignore `Retry-After` and retry immediately were simulated with 12 and 16 users:

| Users | Requests in 90 s | Answers/min | p95 of answered |
|---|---|---|---|
| 12 | 26,726 | 56.7 | 12.5 s |
| 12 (repeat) | 26,632 | 58.6 | 11.8 s |
| 16 | 23,606 | 56.2 | 12.3 s |

Almost every request (99.6%) was rejected. Answer throughput and latency still matched the well-behaved runs.

Rejection costs a lock and a counter, not a model call. A storm therefore wastes network and log volume but does not starve real work.

In production, the per-user rate limit (and API Management in front of it, see [ADR-012](adr/012-azure-deployment-and-cost.md)) would cut such a client off long before this.

## Against the targets

| Target ([PROJECT_SCOPE.md](PROJECT_SCOPE.md)) | Required | Measured | Status |
|---|---|---|---|
| Peak concurrent requests | 10 | 10 with 0% rejected | Met |
| End-to-end latency p95 at peak | ≤ 15 s | 13.2 s | Met, with little margin |
| Retrieval latency p95 | ≤ 1 s | ~44 ms mean under load | Met |
| Requests per day | 1,000 | Capacity ~55/min, about 79,000 per day of pure throughput | Met |
| Time to first token p95 | ≤ 3 s | Equals end-to-end latency (no streaming) | **Deviation, by design** |

### Capacity margin

The expected average load is 1,000 requests over an 8-hour working day. That is about **2 per minute**, against a capacity of about **55 per minute**.

The system is sized for the peak, not the average. The binding constraint is the latency at 10 simultaneous users, not the daily volume.

Twelve or more simultaneous users would see rejections. That is the intended behaviour: a fast "try again in N seconds" is better than a 30-second wait.

### Why there is no streaming (the TTFT deviation)

The API returns the whole answer at once, so the time to first token equals the full latency. This is a deliberate trade-off, not an omission.

Every answer is validated before release (see [GENERATION.md](GENERATION.md)):

- Citations must point at passages the user was allowed to see and that the model was actually given.
- Unsafe links are removed.
- Unverified conflicts are withheld.
- Access to every passage is rechecked against the directory just before the response leaves.

Streaming tokens as they are generated would release text before these checks run. The only way to then "take back" a leaked sentence is to show the user something and retract it.

For an internal policy assistant, a wrong or unauthorised sentence that appears and disappears is worse than a 10-second wait.

If the TTFT target becomes binding, the options are, in order:

1. Show progress events (retrieving, generating, validating) without answer text.
2. Stream validated sentences one at a time, with per-sentence citation checks.
3. Use a faster model or more GPU capacity, so the whole answer arrives sooner.

## How to scale it

In order of cost, given that the GPU is the constraint:

1. **A smaller or quantised generation model.** This is the cheapest option but changes answer quality, so it must pass the same QA and judge evaluation first.
2. **A second GPU or GPU node.** Each node runs its own Ollama behind a load balancer. The API is stateless apart from the gate, so API instances scale horizontally.

   The gate is per process. With N API replicas, each needs `MAX_CONCURRENT_GENERATIONS` set to that replica's share of model capacity, or a shared limiter (for example Redis) is needed.
3. **A managed model endpoint** (Azure OpenAI). Throughput then comes from a provisioned or pay-per-token quota instead of hardware. The gate stays, to keep within the quota and return `Retry-After` rather than a 429 from upstream. See [ADR-012](adr/012-azure-deployment-and-cost.md).

## Reproducing

```bash
uv run python -m scripts.dev_identity seed-load-users --count 20
uv run python -m eval.load.run_load --levels 1 2 4 8 --duration 90 --label gate2
uv run python -m eval.load.run_load --burst 30 --label burst30
uv run python -m eval.load.run_load --levels 12 16 --no-backoff --label storm
```

The API must be running with the configuration above. For a gate-1 comparison, restart it with `MAX_CONCURRENT_GENERATIONS=1`.
