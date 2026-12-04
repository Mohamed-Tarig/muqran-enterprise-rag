# ADR-002 — Ingestion Execution Model

Status: Accepted | Day 02

## Context

Parsing and embedding are expensive and must not block interactive requests.

## Alternatives considered

Synchronous processing inside the application; independent background jobs.

## Decision

Use independent asynchronous ingestion workers and a durable job queue, bounded retries, failed-job tracking and controlled concurrency.

## Consequences and trade-offs

Improved responsiveness and failure isolation; additional job lifecycle and resource management complexity. Shared GPU resources remain a constraint.

## Validation plan

Test worker restart, retry exhaustion, idempotency and query latency during ingestion.

Implementation details are deferred; this record does not claim completed implementation or measured results.
