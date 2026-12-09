# Deployment

The whole system runs from `compose.yaml` using one application image. The production target on Azure is described in [ADR-012](adr/012-azure-deployment-and-cost.md). Measured capacity is in [PERFORMANCE.md](PERFORMANCE.md).

## One image, three roles

The `Dockerfile` builds a single image, `muqran-knowledge-hub`. The command decides what it does:

| Service | Command | Runs |
|---|---|---|
| `migrate` | `alembic upgrade head` | Once, then exits. The API and the worker wait for it to complete successfully. |
| `api` | `uvicorn app.main:app` (default) | The query API on port 8000 |
| `worker` | `python -m scripts.run_worker` | The ingestion worker. It reconciles the index on start, then processes jobs. |

Properties of the image:

- **Multi-stage build.** Dependencies are installed with `uv sync --frozen` from `uv.lock`, so the image matches the tested lock exactly. The runtime stage has no uv and no build tools.
- **Non-root.** The process runs as user `muqran`, uid 10001.
- **No secrets inside.** `.dockerignore` excludes `.env*`, `secrets/`, `data/` and evaluation results. Configuration comes from the environment at run time.
- **Public key only.** The JWT *public* key is mounted read-only into the API. The private key never leaves the identity provider (Entra ID in production, `scripts/dev_identity.py` locally).
- **Health check.** `HEALTHCHECK` calls `/health` (liveness). Orchestrators should route traffic on `/ready`, which also checks PostgreSQL, Qdrant and that the serving index has the expected schema and coverage.

## Running locally

```bash
cp .env.example .env                 # then set the passwords
uv run python -m scripts.dev_identity init-keys
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose up -d --build
```

All ports are bound to `127.0.0.1` only.

### What "up" means

The health states do not all mean the same thing:

- **`healthy` on the API** means the process answers `/health`.
- **`/ready`** means PostgreSQL and Qdrant are reachable and the serving index has the expected schema and covers every active document version.
- **Model availability is not checked by either.** Ask a real question after every start.

On a **fresh volume**, `/ready` stays false until the corpus has been synchronized and indexed. Synchronization runs on the host, because the source folder is not mounted into the containers. It stores the raw files under the shared `./data`, where the containerized worker picks them up. The steps are:

```bash
uv run python -m scripts.sync_sources   # on the host: reads ~/projects/muqran-knowledge-sources,
                                        # stores raw files under ./data, queues jobs
docker compose logs -f worker                               # wait for the jobs to finish
curl -s localhost:8000/ready                                # index: true
```

Then run the smoke test, which asks one authenticated question:

```bash
T=$(uv run python -m scripts.dev_identity token <user>@muqran.example)
curl -s -X POST localhost:8000/v1/ask -H "Authorization: Bearer $T" \
     -H 'Content-Type: application/json' \
     -d '{"question": "How many days of annual leave do employees get?"}'
```

### Worker permissions

The image's default user is uid 10001. `./data` is a bind mount owned by the host user, so the worker runs as `HOST_UID:HOST_GID` and can write artifacts there. It is still not root.

With a named volume instead of a bind mount, the worker can keep uid 10001.

### Database credentials (local only)

`migrate`, `api` and `worker` all use the bootstrap user from `.env`, which owns the database. That is acceptable on a developer machine only. A compromised API process would then have administrative access to directory, job and audit data.

In production, each role has its own least-privilege login (see [ADR-012](adr/012-azure-deployment-and-cost.md), Network).

Inside the compose network, the containers reach each other by service name: `postgres`, `qdrant`. These addresses are set in `compose.yaml` and override the `localhost` values that `.env` uses for running the app outside containers.

### The model server

By default, the containers use the Ollama that runs on the host, through `host.docker.internal`. Ollama on Linux listens on `127.0.0.1` by default, which containers cannot reach. Either:

- make the host's Ollama listen on the Docker bridge (`OLLAMA_HOST=0.0.0.0` in its service environment, with a firewall rule so it is not exposed beyond the host); or
- run Ollama in a container with the GPU:

  ```bash
  # stop the host Ollama first: both would hold the GPU
  COMPOSE_OLLAMA_URL=http://ollama:11434 docker compose --profile gpu up -d
  docker compose exec ollama ollama pull qwen3:8b
  docker compose exec ollama ollama pull qwen3-embedding:0.6b
  ```

The container sets `OLLAMA_NUM_PARALLEL=2` to match `MAX_CONCURRENT_GENERATIONS=2`. The reason is in [PERFORMANCE.md](PERFORMANCE.md).

## Verified

On the reference machine, with `postgres` and `qdrant` already running and populated (not a fresh volume), `docker compose up -d migrate api worker`:

1. applied migrations and exited 0;
2. started the API, which became `healthy`, and `/ready` returned `{"postgres": true, "qdrant": true, "index": true}`;
3. started the worker, which reconciled the 32 indexed documents (no activation changes, no orphans);
4. answered an authenticated `/v1/ask` with a cited answer, end to end through the containers.

Inside the container, `id` showed uid 10001, and `/app` contained no `.env`. The only file under `/app/secrets` was the mounted public key.

The Ollama container in the `gpu` profile was **not** tested, because it would compete with the host's Ollama for the one GPU. That run used the host's Ollama, through a temporary port forward.

## Release order

The local order below follows the current code, in which the API and the worker each take the index generation from their own settings.

1. **Build** the image once and tag it with the commit.
2. **Migrate.** Run `migrate`. Migrations are expand-then-contract, so the running revision keeps working against the new schema.
3. **Roll out the code.**
   - **If the index generation is unchanged:** roll out `api`, which takes traffic only when `/ready` is true, then `worker`.
   - **If the chunker, embedding model or lexical encoder changed, the generation name changes:**
     1. Stop the old worker.
     2. Start the new worker and run a backfill into the new collection while the old API keeps serving the old one.
     3. Roll out the API once the new collection covers every active version. Before that point, the new API's `/ready` is false, so it would not take traffic anyway.

   One worker version runs at a time, because jobs do not yet record their target generation (ADR-008).
4. **Rollback.**
   - Code: redeploy the previous image.
   - Index: point the settings back to the previous generation. Its collection is kept, but it stops receiving updates once the new generation serves. A rollback after new documents arrived must be followed by a reconcile or backfill.

   The production design closes this gap with a separate serving-generation setting and dual-writes (ADR-012, Model serving).
