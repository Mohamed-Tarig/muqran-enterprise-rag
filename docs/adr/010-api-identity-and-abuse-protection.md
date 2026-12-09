# ADR-010 — API Identity, Authorization and Abuse Protection

Status: Accepted | Milestone 05

## Context

Until Milestone 04 the caller's groups were a function argument: the evaluation passed them in. An API that accepted groups, a role or a user ID from the request would let any employee claim `hr_managers` and read salary bands. FR-20 to FR-22 require an authenticated user, permissions from a trusted source, and no disclosure through answers or citations.

The API also fronts a single 12 GB GPU. A burst of questions, accidental or not, would queue behind the model until every request times out.

## Decision

### Identity: bearer tokens from the identity provider

- The API accepts only `Authorization: Bearer <JWT>`, signed RS256 by the identity provider. It validates the signature, `iss`, `aud`, `exp`, `iat` and `sub`. Symmetric algorithms and `none` are rejected.
- The only claim used is `sub`, the provider's stable user ID (the Entra object ID). Group, role or department claims in the token are ignored.
- Locally, `scripts/dev_identity.py` plays the provider: it holds the private key and issues tokens. In production that script and key do not exist. The API is configured with the provider's issuer, audience and public key (Entra ID JWKS).

### Authorization: groups from the user directory on every request

- `users` and `group_memberships` mirror the directory (in production, synchronized from Entra ID). On every request the subject is resolved to an active user and their groups.
- Disabling a user or removing a group applies to the next question, not when the token expires. Unknown or disabled users get 403.
- Request bodies accept only the question (`extra = "forbid"`), so there is no field through which a caller can supply groups.

### What leaves the API

The response contains the answer, its status and citations (document ID, title, version, type, section). It contains no passages, scores or warnings. A citation names a document the user can already read: retrieval filters by ACL, and the service re-authorizes cited passages after generation.

### Abuse and capacity

- **Per-user rate limit**: a token bucket of 10 questions per minute, returning 429 with `Retry-After`.
- **Generation gate**: at most 2 concurrent answers. A request that cannot get a slot within 20 s gets 503 with `Retry-After`, instead of joining a queue that only makes every request time out.
- **Question length**: 1,000 characters at most, validated before any retrieval.

### Audit before release

Every answer is written to `query_audit` (user, groups at the time, question, status, cited and retrieved documents, warnings, model, index generation, timings) before the response is sent. If the audit write fails, the answer is not released (503). Feedback (`POST /v1/feedback`) is accepted only on the caller's own request ID. Someone else's ID gets the same 404 as an unknown one.

### Telemetry without content

Logs are JSON lines with a server-generated request ID, user ID, status, cited document IDs, warning types and stage timings. They contain no question or answer text. Prometheus metrics have the same rule. Question text lives only in `query_audit`, whose access is restricted separately.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Groups as a token claim | Entra puts groups in tokens, but only up to a limit (overage beyond about 200), and a claim is frozen until the token expires. A revocation must apply immediately |
| API keys per user | No single sign-on, no expiry by default, and keys end up shared |
| Session cookies | The clients are an SPA and Teams, which use bearer tokens. CSRF would become a concern |
| Rate limit in Redis | Correct for several instances. One instance does not need it. Documented as the scale-out step, or Azure API Management `rate-limit-by-key` |
| Release the answer when the audit write fails | Availability over traceability. For an HR and policy assistant, an untraceable answer is the worse failure |

## Consequences

- Each request costs one directory lookup (two indexed queries). That is acceptable at 10 concurrent requests. A cache would trade freshness of revocation for latency.
- The rate limiter and gate are per process. Running more API replicas multiplies both limits until they move to shared infrastructure.
- Token revocation before expiry (for example a stolen token) depends on the directory check: disabling the user blocks the token on the next request.
- Prompt injection is measured separately (see [SECURITY.md](../SECURITY.md)). Identity checks do not stop a poisoned document.
