# ADR-006 — Deployment Architecture

Status: Accepted | Day 02

## Context

A single engineer has 30 days and limited local resources.

## Alternatives considered

Modular monolith; independently deployed microservices for each module.

## Decision

Use a containerized modular application, independent ingestion worker and separate model runtime boundary. Maintain explicit module interfaces for selective future extraction.

## Consequences and trade-offs

Lower operational overhead and more time for RAG evaluation; less independent scaling of application modules initially.

## Validation plan

Verify reproducible deployment, module boundaries, worker independence and resource contention.

## Outcome (Milestone 07)

Implemented as one container image with three roles (API, worker, migration job), run with Docker Compose; the model runtime stays a separate service (host Ollama or a GPU container). Measured capacity and the resource contention on the single GPU are in [PERFORMANCE.md](../PERFORMANCE.md); the run and release procedure is in [DEPLOYMENT.md](../DEPLOYMENT.md); the production target on Azure is [ADR-012](012-azure-deployment-and-cost.md).
