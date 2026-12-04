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

Implementation details are deferred; this record does not claim completed implementation or measured results.
