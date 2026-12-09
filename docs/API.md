# Query API

Milestone 05 puts the answer service behind an authenticated HTTP API. Design decisions are in [ADR-010](adr/010-api-identity-and-abuse-protection.md), and the threat model and injection results are in [SECURITY.md](SECURITY.md).

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/v1/ask` | Bearer | Ask a question; returns an answer with citations or "not found" |
| `POST` | `/v1/feedback` | Bearer | Rate one of your own answers (+1 / −1, optional comment) |
| `GET` | `/v1/me` | Bearer | Who the API thinks you are: directory identity and groups |
| `GET` | `/health` | none | Liveness |
| `GET` | `/ready` | none | Readiness (PostgreSQL, Qdrant) |
| `GET` | `/metrics` | none in the app: must be blocked at the gateway and scraped on the internal network | Prometheus metrics |

### `POST /v1/ask`

```json
{"question": "كم يوم إجازة سنوية للدرجة G3؟"}
```

```json
{
  "request_id": "a12c8e696ab4481f81927a080cc7af49",
  "status": "answered",
  "answer": "الدرجة الوظيفية G3 تستحق 25 يوماً إجازة سنوية (أيام عمل).",
  "language": "ar",
  "citations": [{"number": 1, "document_id": "HR-POL-001", "title": "سياسة الإجازات",
                 "version": 2, "document_type": "policy",
                 "section": ["سياسة الإجازات", "2. الإجازة السنوية", "2.1 الاستحقاق"]}]
}
```

`status` is `answered`, `conflict` (two official documents disagree; both are cited) or `insufficient_evidence` (a fixed "not found" message, no citations).

| Code | When |
|---|---|
| 401 | No token, a malformed token, or one that is expired, for another audience, from another issuer, or wrongly signed |
| 403 | Valid token without the `Knowledge.Ask` scope; the user is unknown to the directory or disabled (also when disabled while the answer was being generated) |
| 413 | Request body over 16 KiB, checked before the body is parsed or the caller authenticated |
| 422 | Empty question, more than 1,000 characters, or any field other than `question` |
| 429 | More than 10 questions per minute for this user (`Retry-After`, rounded up) |
| 503 | Generation line full (2 running + 8 waiting), no slot within 20 s, the model backend failed, or the audit record could not be written. Always with `Retry-After` |
| 500 | Unexpected error: a generic body, with `X-Request-ID` for support |

A model outage is a 503, never an `insufficient_evidence` answer: "the documents do not say" and "the model is down" must not look the same to a client or in the metrics.

If the user's groups change while their answer is generated, the directory is read again before release and every passage the model saw is rechecked against the new groups. If any is no longer readable, the fixed "not found" text is returned.

## Running locally

```bash
uv run alembic upgrade head
uv run python -m scripts.dev_identity init-keys     # secrets/ (git-ignored)
uv run python -m scripts.dev_identity seed-users    # fictional employees
uv run uvicorn app.main:app --port 8000

TOKEN=$(uv run python -m scripts.dev_identity token sara.alharbi@muqran.example)
curl -s localhost:8000/v1/ask -H "Authorization: Bearer $TOKEN" \
     -H 'content-type: application/json' -d '{"question":"How many leave days for G3?"}'
```

Seeded users:

| User | Groups | Use it to see |
|---|---|---|
| `sara.alharbi` | all_employees | The default view |
| `noura.alqahtani` | + hr_managers | Salary bands (HR-POL-003) |
| `khalid.alotaibi` | + it_admins | Admin runbooks |
| `faisal.alshehri` | + it_managers | IT management documents |
| `omar.alzahrani` | + operations_managers | Delegation of authority matrix |
| `reem.aldossary` | + executives | Executive documents |
| `ahmed.former` | disabled | 403 |

Same question, two users (measured):

| User | "What is the salary range for grade G5?" |
|---|---|
| sara.alharbi | `insufficient_evidence` ("I couldn't find this in the documents available to you.") |
| noura.alqahtani | "22,000 to 31,000", citing HR-POL-003 |

The employee's answer does not reveal that a restricted document exists.

## Client rendering

Render `answer`, citation titles and sections as **plain text**: no Markdown links or images, no HTML. The API withholds answers that contain links outside `muqran.example` (including internationalized hosts and `javascript:`/`data:` URLs), but titles come from source documents, and a client that renders them as Markdown would reopen the phishing and image-exfiltration paths.

## Observability

- **Request ID**: generated server-side for every request, returned in `X-Request-ID` (also on 500s) and in the body, and used as the audit key.
- **Logs**: JSON lines with the request ID, user ID, status, cited document IDs, warning types, retrieval, generation and total milliseconds, and token counts. They contain no question or answer text. Errors are logged by exception type only, and the database engine hides bound parameters, so a failed audit insert cannot leak a question into logs.
- **Metrics**: `muqran_http_requests_total{route,status}`, `muqran_answers_total{status}`, `muqran_answer_warnings_total{warning}`, `muqran_rejections_total{reason}` and `muqran_stage_seconds{stage}` (retrieval, generation, total).
- **Audit**: `query_audit` holds one row per answer: user, groups at the time, question, status, cited and retrieved documents, warnings, model, index generation and timings. It is the only place where question text is stored.

Useful questions the metrics answer: the share of `insufficient_evidence` (a rising share can mean an index or ingestion problem), `ungrounded_numbers` and `untrusted_link` warnings (model or content drift), 429 and 503 rejections (capacity), and p95 of the generation stage.
