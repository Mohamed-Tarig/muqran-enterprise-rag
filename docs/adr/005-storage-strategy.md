# ADR-005 — Storage Strategy

Status: Accepted | Day 02

## Context

Transactional state, search and intermediate artifacts have distinct access patterns.

## Alternatives considered

Single database; specialized storage.

## Decision

Use relational storage as authority for state, permissions and active versions; a rebuildable search index for retrieval; artifact storage for intermediate outputs. Activate versions with a relational transaction after index readiness.

## Consequences and trade-offs

Specialization and flexibility versus cross-store consistency and operational overhead. No distributed transaction is assumed.

## Validation plan

Inject failure between staging and activation; verify queries use eligible versions and recovery is idempotent.

Implementation details are deferred; this record does not claim completed implementation or measured results.
