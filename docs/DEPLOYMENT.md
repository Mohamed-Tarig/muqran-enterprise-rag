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
docker compose up -d --build         # postgres, qdrant, migrate, api, worker
curl -s localhost:8000/ready
```

All ports are bound to `127.0.0.1` only.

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

On the reference machine, starting from the running `postgres` and `qdrant`, `docker compose up -d migrate api worker`:

1. applied migrations and exited 0;
2. started the API, which became `healthy`, and `/ready` returned `{"postgres": true, "qdrant": true, "index": true}`;
3. started the worker, which reconciled the 32 indexed documents (no activation changes, no orphans);
4. answered an authenticated `/v1/ask` with a cited answer, end to end through the containers.

Inside the container, `id` showed uid 10001, and `/app` contained no `.env`. The only file under `/app/secrets` was the mounted public key.

## Release order

The steps below are the same locally and on Azure:

1. Build the image once and tag it with the commit.
2. Run `migrate`. Migrations are expand-then-contract, so the old API revision keeps working against the new schema.
3. Roll out the new `api` revision. Traffic moves only when `/ready` is true.
4. Roll out the `worker`.
5. Changing the chunking or embedding configuration does **not** change the serving index in place. The worker builds a new index generation, and it is activated only after its coverage check passes (ADR-008). Rollback means re-activating the previous generation.
