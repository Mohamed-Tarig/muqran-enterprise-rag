
# Engineering Baseline — Day 03

## Development Environment

- Windows 11 + WSL Ubuntu 24.04
- Python 3.12.3
- NVIDIA RTX 3060 (12 GB VRAM)
- Physical RAM: 16 GB
- WSL RAM: 7.7 GiB
- Docker: 29.9.3
- Docker Compose: 5.7.0
- uv: 0.13.12

## Infrastructure Baseline

| Service | Version | Idle RAM | CPU |
|---|---|---|---|
| PostgreSQL | 17.6 | 23.07 MiB | 0.00% |
| Qdrant | 1.17.0 | 62.42 MiB | 0.30% |

Combined container memory: 85.49 MiB.

Measurements represent idle infrastructure without
indexed documents, loaded models, or user traffic.

## Reliability Validation

- PostgreSQL connectivity: PASS
- Qdrant connectivity: PASS
- Liveness endpoint: PASS
- Readiness endpoint: PASS
- Qdrant failure detection: PASS
- Recovery without application restart: PASS

## Code Quality

- Automated tests: 3 passed in 0.86s
- Warnings: 0
- Ruff linting: PASS
- Ruff formatting: PASS

## Deferred Exercise

- Implement PostgreSQL failure readiness test.
- Explain mocking vs. integration testing.
