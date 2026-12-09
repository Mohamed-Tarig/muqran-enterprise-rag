# Performance and Capacity

What the system can serve on the reference machine, how that was measured, and how it compares with the targets in [PROJECT_SCOPE.md](PROJECT_SCOPE.md).

Every number comes from `eval/load/run_load.py`. The raw results are in `eval/results/load_*.json`. Each file records the exact command, the server settings that produced it (`server_note`), the send duration, the actual elapsed time, and every answered request's latency.

## Reference machine and configuration

| Item | Value |
|---|---|
| GPU | RTX 3060, 12 GB |
| Host | WSL2, 12 GB RAM |
| Generation model | qwen3:8b on Ollama, `OLLAMA_NUM_PARALLEL=2` |
| Embedding model | qwen3-embedding:0.6b on the same Ollama |
| Retrieval | `RETRIEVAL_MODE=auto`: dense, plus hybrid only for identifier queries |
| Admission | `MAX_CONCURRENT_GENERATIONS=2`, `GENERATION_MAX_WAITING=8`, `Retry-After: 5` |
| Rate limit | `RATE_LIMIT_PER_MINUTE=1000` for the test. The default of 10 per user would otherwise be what gets measured. |
| Index | 32 documents, structure-aware chunks, dense + BM25 vectors in Qdrant |

## Method

The tests use closed-loop virtual users:

- **Users.** Each virtual user signs in as its own directory user (`loadtest.01`–`20`).
- **Requests.** A user sends a random question from the QA set, waits for the full answer, and sends the next one with no think time. This is the worst case for the GPU.
- **Rejections.** A rejected request (429 or 503) waits for the `Retry-After` the server sent, as the API contract asks. "Storm" users ignore it.
- **Run length.** Each level sends for 90 seconds on a warm model. Requests already in flight then finish, so a level takes 90–106 seconds. Rates are computed over the actual elapsed time.

What is recorded:

- **Outcomes.**
  - HTTP status.
  - Application status. A `200` can be `answered`, `insufficient_evidence` or `conflict`.
  - Each rejection's reason (rate limit, capacity, unavailable), and whether it carried `Retry-After`.
  - Transport errors, counted rather than crashing the run.
- **Server stages.** These come from the `muqran_stage_seconds` histogram in `/metrics`, read before and after each level from the same single process.
  - `queue` is the time spent waiting for a generation slot, measured directly.
  - `retrieval`, `generation` and `total` are the other stages.
  - For each stage there is a count, a mean and an upper bound on p95 taken from the histogram buckets.
- **GPU.** Peak memory and mean utilisation, sampled once per second with `nvidia-smi`.

**Latency** is end to end as the client sees it: from sending the request to having the whole JSON answer. Percentiles are nearest-rank over answered (`200`) requests only, so fast rejections cannot flatter them.

## Results

### Throughput and latency against concurrency

| Users | HTTP 200/min | of which `answered`/min | p50 | p95 | p99 | Rejected |
|---|---|---|---|---|---|---|
| 1 | 39.1 | 31.8 | 1.5 s | 2.1 s | 2.8 s | 0 |
| 2 | 56.0 | 45.5 | 2.1 s | 3.2 s | 3.9 s | 0 |
| 4 | 57.7 | 45.5 | 4.0 s | 5.8 s | 7.0 s | 0 |
| 8 | 60.2 | 45.9 | 7.8 s | 9.5 s | 10.7 s | 0 |
| **10 (target peak)** | **57.7** | **51.1** | **10.3 s** | **12.3 s** | **13.5 s** | **0** |
| 12 | 62.7 | 50.4 | 9.5 s | 11.0 s | 11.3 s | 27% (36 capacity, 1 connection reset) |
| 16 | 53.3 | 40.8 | 10.1 s | 17.2 s | 19.2 s | 54% (108 capacity) |

Source: `load_gate2.json`, run before the per-caller Retry-After rule described under "Retry storm". At 1–10 users nothing was rejected. At 12–16 users every client honoured `Retry-After`. The rule therefore does not change these rows.

**Throughput.** It saturates at about **55–60 completed requests per minute** from two users upward. Extra users add waiting, not answers.

**Abstentions.** About one in five `200`s is an abstention (`insufficient_evidence`). The QA set includes unanswerable questions, and restricted ones the load-test users (all employees, no special groups) may not see. These are correct outcomes, but not answers. "Answers per minute" without that split would overstate capacity for answerable questions, which is about **45–50 per minute**.

**p95 at 16 users.** It rises to 17 s even though the waiting line is capped at eight. Queue wait depends on how long the requests ahead take to generate, and some generations take up to 5 s. With a full line, a request can wait behind several long generations. The line cap bounds the **number** of requests ahead of you, not the **time**.

### Where the time goes

| Users | Queue (mean) | Retrieval (mean) | Generation (mean) | Total in server (mean) | Stage observations |
|---|---|---|---|---|---|
| 1 | 0.0 s | 26 ms | 1.5 s | 1.5 s | 59 |
| 4 | 2.0 s | 37 ms | 2.0 s | 4.1 s | 90 |
| 8 | 5.7 s | 40 ms | 1.9 s | 7.7 s | 97 |
| 10 | **7.9 s** | **41 ms** | **2.0 s** | **10.0 s** | 96 |

Each row's stages come from the same set of requests: the counts match. They add up: queue plus retrieval plus generation is about the total.

At the target peak, **8 of the 10 seconds is waiting for a generation slot**. The model call takes 2 seconds and retrieval 41 ms. More model capacity is the only lever that helps. Faster retrieval would not change what users see.

**Retrieval p95** is at most **100 ms** at every level, from the histogram bucket bounds. Against a target of 1 s, that is met by a wide margin.

### Generation slots: 1 vs 2

| Slots | Users | HTTP 200/min | `answered`/min | p95 |
|---|---|---|---|---|
| 1 | 2 | 33.9 | 28.1 | 5.1 s |
| 2 | 2 | 56.0 | 45.5 | 3.2 s |
| 1 | 4 | 42.3 | 34.1 | 7.3 s |
| 2 | 4 | 57.7 | 45.5 | 5.8 s |

Sources: `load_gate1.json`, `load_gate2.json`.

At four users, two slots give **36% more throughput** than one, and a lower p95. Single-sequence decoding is memory-bound, and the GPU has idle time that a second sequence fills.

Three or more slots were not tried. Each slot needs its own KV cache, and memory already peaks at about 8.2 GB of 12.

The API's limit stays equal to `OLLAMA_NUM_PARALLEL`. A wider gate would only move the queue from the API, where it is bounded and measured, into Ollama, where it is neither.

### Burst

Thirty requests were sent at the same instant (`load_burst30.json`):

| Outcome | Count | Time |
|---|---|---|
| Answered (`200`) | 10 (8 answered, 2 abstained) | the last after 16.3 s |
| Rejected: `503`, reason capacity, with `Retry-After` | 20 of 20 | slowest rejection 130 ms |

The gate admits exactly its capacity, 2 running plus 8 waiting. It tells everyone else straight away, so they do not hold connections until a timeout.

### Retry storm: misbehaving clients next to well-behaved ones

Ten well-behaved users (honouring `Retry-After`) and ten storm users (retrying at once) ran together, against the same server.

**First run** (`load_storm-mixed.json`), with the gate as originally built:

| Cohort | Requests | HTTP 200/min | p95 |
|---|---|---|---|
| Well-behaved | 174 | **5.9** | 16.6 s |
| Storm | 9,615 | **41.3** | 14.8 s |

**This was a real defect.** Whenever a slot freed, a storm client asked for it within milliseconds. Polite clients were still sleeping through their five seconds. Total throughput was fine, but it went almost entirely to the clients breaking the contract.

An earlier storm test had only storm users. It showed steady total throughput and was read as "a storm does no harm". It could not show who got the throughput.

**The fix** ([limits.py](../app/security/limits.py)): the gate remembers each caller's `Retry-After`. Until it has passed, that caller is rejected again **without being considered for a place in line**. These rejections are counted as `capacity_retry_too_early` in `muqran_rejections_total`. Retrying early gains nothing, so everyone competes on equal terms.

**After the fix** (`load_storm-mixed-enforced.json`):

| Cohort | Requests | HTTP 200/min | p95 |
|---|---|---|---|
| Well-behaved | 74 | **32.9** | 21.9 s |
| Storm | 21,946 | **4.0** | 15.6 s |

Fairness is restored: the polite clients now get most of the throughput. Two costs remain, and they are measured, not fixed:

- **Lower total throughput.** It fell to about 37 per minute, from about 58. The storm sends about 240 requests per second. Each one is authenticated (JWT signature, then a directory lookup in PostgreSQL) before it can be refused. That competes with real work for the API's CPU and database connections.
- **Higher latency for the polite users.** Their p95 rose to 22 s, above the 15 s target.

The remedy is to refuse such traffic before it reaches the API:

- **Locally:** the per-user rate limit at its production setting of 10 per minute turns a storm into cheap `429`s.
- **In production:** quotas in API Management, keyed on the caller's identity ([ADR-012](adr/012-azure-deployment-and-cost.md)).

A further step would be to check the caller's back-off using the token subject, before the directory lookup.

## Against the targets

| Target ([PROJECT_SCOPE.md](PROJECT_SCOPE.md)) | Required | Measured | Status |
|---|---|---|---|
| Peak concurrent requests | 10 | 10, nothing rejected | Met |
| End-to-end p95 at peak | ≤ 15 s | 12.3 s | Met, with modest margin |
| Retrieval p95 | ≤ 1 s | ≤ 100 ms (histogram bound) | Met |
| Requests per day | 1,000 | Saturation about 55/min completed | Met (see below) |
| Time to first token p95 | ≤ 3 s | Equals end-to-end latency (no streaming) | **Deviation, by design** |
| Behaviour above capacity | not specified | Rejected within 130 ms with `Retry-After`; fair between clients | Added |

### Capacity margin

The expected load is 1,000 requests over an 8-hour working day: about **2 per minute** on average, against a saturation of about **55 per minute**.

The system is therefore sized by the **peak**, 10 people asking at the same moment, not by the daily volume. A thirteenth simultaneous user gets a fast "retry in N seconds" instead of a long wait. That is a deliberate choice.

### Why there is no streaming (the TTFT deviation)

The API returns the whole answer at once, so the time to first token equals the full latency. This is a deliberate trade-off.

Every answer is validated before release (see [GENERATION.md](GENERATION.md)):

- Citations must refer to passages the user may see and that the model was actually given.
- Unsafe links are removed.
- Unverified conflicts are withheld.
- Access to every passage is rechecked against the directory just before the response leaves.

Streaming tokens as they are generated would show text before these checks run, and a sentence the user has seen cannot be withdrawn. For an internal policy assistant, a wrong or unauthorised sentence that appears and then disappears is worse than a ten-second wait.

If the TTFT target becomes binding, the options are, in order:

1. Progress events (retrieving, generating, validating) with no answer text.
2. Validated sentences streamed one at a time, with per-sentence citation checks.
3. A faster model or more model capacity.

## Limits of these measurements

- **One machine, one GPU, warm model.** A cold start (model load) is not included.
- **The questions come from the QA set** and are mostly short. Longer questions or larger contexts would make generation, and so the queue, slower.
- **Each level ran once.** The run-to-run variation is unknown, so differences of a few requests per minute should not be read as real.
- **Closed loop.** Clients slow down when the server does, so the steady-state latencies are somewhat optimistic. The burst and storm tests cover the open-loop side only partly.
- **The stage p95 values are histogram bucket bounds** (for example "at most 100 ms"), not exact percentiles.

## How to scale it

In order of cost, given that the GPU is the constraint:

1. **A smaller or quantised generation model.** This is the cheapest option but changes answer quality, so it must pass the same QA, injection and judge evaluation first.
2. **More GPU nodes**, each with its own model server, behind a load balancer. The API is stateless apart from the gate and the rate limiter, which then need a shared store (see [ADR-012](adr/012-azure-deployment-and-cost.md), "Admission across replicas").
3. **A managed model endpoint** (Azure OpenAI). Throughput then comes from a requests-per-minute and tokens-per-minute quota, enforced with a shared budget across replicas. See [ADR-012](adr/012-azure-deployment-and-cost.md).

## Reproducing

```bash
uv run python -m scripts.dev_identity seed-load-users --count 20

# Server under test (the stock rate limit of 10/min per user would be the bottleneck)
RATE_LIMIT_PER_MINUTE=1000 uv run uvicorn app.main:app --port 8077 &

uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \
    --levels 1 2 4 8 10 12 16 --duration 90 --label gate2 --server-note "gate=2 ..."
uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \
    --burst 30 --label burst30 --server-note "gate=2 ..."
uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \
    --levels 10 --storm-users 10 --duration 90 --label storm-mixed-enforced --server-note "..."

# One generation slot, for comparison (restart the server first)
MAX_CONCURRENT_GENERATIONS=1 RATE_LIMIT_PER_MINUTE=1000 uv run uvicorn app.main:app --port 8077 &
uv run python -m eval.load.run_load --base-url http://127.0.0.1:8077 \
    --levels 2 4 --duration 90 --label gate1 --server-note "gate=1 ..."
```

Against the Compose stack, use `--base-url http://127.0.0.1:8000` and set `RATE_LIMIT_PER_MINUTE` in `.env`.
