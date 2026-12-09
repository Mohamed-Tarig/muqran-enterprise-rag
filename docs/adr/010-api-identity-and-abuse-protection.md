# ADR-010 — API Identity, Authorization and Abuse Protection

Status: Accepted | Milestone 05

## Context

Until Milestone 04 the caller's groups were a function argument: the evaluation passed them in. An API that accepted groups, a role or a user ID from the request would let any employee claim `hr_managers` and read salary bands. FR-20 to FR-22 require an authenticated user, permissions from a trusted source, and no disclosure through answers or citations.

The API also fronts a single 12 GB GPU. A burst of questions, accidental or not, would queue behind the model until every request times out.

## Decision

### Identity: bearer tokens from the identity provider

- The API accepts only `Authorization: Bearer <JWT>`, signed RS256 by the identity provider. It validates the signature, `iss`, `aud`, `exp`, `iat` and `sub`. Symmetric algorithms and `none` are rejected.
- The token must carry the delegated scope `Knowledge.Ask` in `scp`. A correctly signed token for the same audience issued for another operation, or an ID token, gets 403 (`insufficient_scope`).
- The only identity claim used is the subject. Group, role or department claims in the token are ignored.
- Locally, `scripts/dev_identity.py` plays the provider: it holds the private key and issues tokens. In production that script and key do not exist.

**Mapping to Entra ID (not implemented; what changes):**
- Entra's `sub` is pairwise (different for each application), while Graph and directory sync use the object ID. The user key becomes the verified pair (`tid`, `oid`), with `tid` checked against the company tenant.
- The single PEM file becomes a JWKS resolver on the tenant's discovery document, cached, with a bounded refresh when a token carries an unknown `kid`. Otherwise a routine signing-key rollover turns every request into a 401 until someone replaces the file and restarts.
- The client (SPA or Teams) and the API are separate app registrations, so client ID tokens never carry the API audience.
- Application (client-credential) tokens carry `roles`, not `scp`. They are refused until a separate policy for service callers exists.

### Authorization: groups from the user directory on every request

- `users` and `group_memberships` mirror the directory (in production, synchronized from Entra ID). On every request the subject is resolved to an active user and their groups.
- Disabling a user or removing a group applies to the next question, not when the token expires. Unknown or disabled users get 403.
- Request bodies accept only the question (`extra = "forbid"`), so there is no field through which a caller can supply groups.

### What leaves the API

The response contains the answer, its status and citations (document ID, title, version, type, section). It contains no passages, scores or warnings. A citation names a document the user can already read: retrieval filters by ACL. After generation, the API reads the directory again and, if the groups changed, rechecks every passage the model saw (cited or not). A user disabled during generation gets 403. The answer is audited in both cases.

### Abuse and capacity

- **Per-user rate limit**: a token bucket of 10 questions per minute, returning 429 with `Retry-After`.
- **Generation gate**: at most 2 concurrent answers and 8 waiting. A ninth waiter is rejected at once. A request that cannot get a slot within 20 s gets 503 with `Retry-After`, instead of joining a queue that only makes every request time out. Waiting and generation run on the gate's own thread pool, and the endpoint is async, so a burst cannot occupy the server's shared workers that authentication, feedback and health checks use.
- **Body size**: 16 KiB at most, counted as bytes arrive, before the body is parsed or the caller authenticated (413).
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
- A copied bearer token is usable by anyone until it expires, as long as the account is active (replay). The only revocation is per account: disabling the user blocks every token on the next request. `jti` is not tracked. Preventing replay needs sender-constrained tokens (proof of possession), which is out of scope.
- A model outage returns 503 and is counted as `model_unavailable`, not as an abstention.
- Prompt injection is measured separately (see [SECURITY.md](../SECURITY.md)). Identity checks do not stop a poisoned document.
