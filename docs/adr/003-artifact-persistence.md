# ADR-003 — Intermediate Artifact Persistence

Status: Accepted | Day 02

## Context

Experiments on chunking and embeddings should not require repeating all upstream processing.

## Alternatives considered

Retain only final index records; retain versioned intermediate outputs.

## Decision

Keep parsed and normalized content, chunks, embeddings, metadata and processing configurations with source revision and model provenance. Original documents remain authoritative at their source. Apply access, deletion and retention rules to derived copies.

## Consequences and trade-offs

Reduces reprocessing and supports reproducibility; increases storage and privacy obligations.

## Validation plan

Re-chunk without re-parsing; re-embed without re-chunking; verify deletion propagation and provenance.

Implementation details are deferred; this record does not claim completed implementation or measured results.
