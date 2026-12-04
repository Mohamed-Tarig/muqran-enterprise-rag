# ADR-004 — Retrieval Authorization Strategy

Status: Accepted | Day 02

## Context

Users must not retrieve evidence outside their permissions.

## Alternatives considered

Post-filter top-K results; pre-filter eligible records.

## Decision

Resolve permissions server-side, pre-filter both retrieval modes, and recheck evidence before generation. Deny by default; the LLM is not an authorization authority.

## Consequences and trade-offs

Reduces unauthorized exposure and top-K crowding; filter performance and permission freshness require careful design.

## Validation plan

Test restricted queries, permission changes, unavailable authorization state and both search modes.

Implementation details are deferred; this record does not claim completed implementation or measured results.
