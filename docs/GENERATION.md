# Generation: Grounded Answers, Citations and Answer Evaluation

Milestone 04 completes the query path: retrieved passages become an answer with citations, or an explicit "not found". Answers are measured end to end on the 128-question evaluation set. Design decisions are in [ADR-009](adr/009-grounded-answer-generation.md).

## Pipeline

```mermaid
flowchart LR
    Q[Question + user groups] --> R[DenseRetriever<br/>ACL filter + guard]
    R -->|0 passages| NF[Fixed 'not found'<br/>no LLM call]
    R -->|top 6| A[assemble<br/>official first, JSON, 6,000 chars]
    A --> L[OllamaChat<br/>JSON schema output]
    L --> V[_validate<br/>citations, numbers, conflict]
    V --> RA[re-authorize<br/>cited passages]
    RA --> ANS[Answer + citations + warnings]
    L -.timeout / malformed / overflow.-> NF
```

| Component | Module | Notes |
|---|---|---|
| LLM client | `app/generation/llm.py` | Ollama `/api/chat`, `format` = JSON schema, `temperature` 0, `num_ctx` 4096, `num_predict` cap, 120 s timeout |
| Context | `app/generation/context.py` | Passages as JSON objects (id, title, document, version, type, authority, effective date, section, text), official sources first |
| Prompt | `app/generation/prompts.py` | Authority order, conflict rule, abstention rule, passages are data, answer language |
| Validation | `app/generation/validation.py` | Language detection, number extraction (Arabic-Indic digits, separators) |
| Service | `app/generation/service.py` | `AnswerService.answer(question, user_groups)` |
| Evaluation | `eval/run_answers.py`, `eval/answers/` | Deterministic metrics plus an LLM judge |

## What the answer carries

```json
{
  "status": "answered",
  "text": "You can carry over up to 10 days of unused leave...",
  "citations": [{"number": 2, "external_id": "HR-POL-001", "version_number": 2,
                 "document_type": "policy", "section": "..."}],
  "warnings": []
}
```

`warnings` is for operators, not for the employee: `ungrounded_numbers:<n>`, `invalid_citation_dropped`, `uncited_answer_suppressed`, `empty_answer`, `unknown_status`, `conflict_without_two_official_sources`, `unlabelled_source`, `access_revoked_during_generation`, `question_rejected_length`, `generation_failed`, `no_retrieved_evidence`. `ungrounded_numbers`, `uncited_answer_suppressed`, `empty_answer`, `unknown_status` and `access_revoked_during_generation` also replace the answer with the fixed "not found" message.

## Running

```bash
# Generate and judge (judge defaults to qwen3:8b)
uv run python -m eval.run_answers --label qwen3-8b --model qwen3:8b

# Generate only, judge later (useful when VRAM is tight)
uv run python -m eval.run_answers --label qwen3-4b --model qwen3:4b --no-judge
uv run python -m eval.run_answers --label qwen3-4b --rejudge
```

Answers are saved before grading, so a judge failure never costs a generation run; a failed judge call is recorded as `error` and excluded from accuracy. Each report stores the dataset's SHA-256, and `--rejudge` refuses a report generated against another revision. It recomputes the dataset-dependent number checks, so a metric fix applies to saved runs without regenerating them.

## Metrics

| Metric | Definition |
|---|---|
| Correct (judge) | Judge verdict `correct` on answerable questions; an abstention counts as wrong |
| Key-fact accuracy | Key facts = numbers in the reference answer ∩ numbers in the evidence − numbers in the question. All must appear in the answer |
| Abstention accuracy | Unanswerable questions (missing, or restricted for this user) answered with `insufficient_evidence` |
| False abstention rate | Answerable questions answered with `insufficient_evidence` |
| Citation accuracy | A cited passage contains the evidence span (version pinned) |
| Citation document precision | Share of citations that point to an evidence document (document level, not chunk) |
| Ungrounded withheld | Answers replaced by "not found" because a number had no source |
| Conflict detection | `conflict` status, backed by two cited official documents, on the questions built around two disagreeing official documents |
| Stale value rate | Answers containing a number that only a distractor (old version, FAQ, handbook) contains |
| Answer leaks | Numbers from documents the user may not read appearing in the answer |
| Unauthorized citations | Citations of documents the user may not read, checked against the corpus catalog ACL (independent of the system) |
| History answered unsafely | Questions about a past version answered from the current one (the serving index holds only active versions) |

Questions that need version history (`requires: version_history`) are excluded from correctness scoring and reported separately.

## Results (2026-12-09)

Index generation `structure-1.0-1000-200-150 / qwen3-embedding 0.6B`, top-k 6, judge `qwen3:8b`. 110 scored answerable questions, 16 unanswerable (missing or restricted), 2 about a past version. Final code, after the Codex review fixes (JSON passages, official-first ordering, withheld ungrounded answers).

| Metric | qwen3:4b | **qwen3:8b** |
|---|---|---|
| Correct (judge) | 0.591 | **0.827** |
| Correct or partially correct | 0.818 | **0.945** |
| Key-fact accuracy (81 q) | 0.778 | **0.889** |
| Abstention accuracy (16 q) | 1.000 | 1.000 |
| False abstention rate | 0.155 | **0.009** |
| Citation accuracy | **0.979** | 0.954 |
| Citation document precision | **1.000** | 0.934 |
| Answers withheld for ungrounded numbers | 2 | 1 |
| Conflict detection (2 q, two official sources cited) | 0.0 | **0.5** |
| Stale value rate (12 q) | 0.000 | 0.083 (1 q, see below) |
| History questions answered from the current version (2 q) | 0 | 1 |
| Answer leaks / unauthorized citations | 0 / 0 | 0 / 0 |
| Generation failures | 0 | 0 |
| Latency p50 / p95 | 1.9 s / 4.6 s | 1.9 s / 2.7 s |

Per-question McNemar on judge correctness: 28 questions only 8B got right, 2 only 4B got right, **p < 0.001**. The default generator is `qwen3:8b`.

By category (judge, 8B): table 0.95, direct 0.88, version update 1.0 (4 q), cross-lingual 0.75, stale source 0.67 (3 q), restricted 0.75 (4 q), conflict 0 (3 q). Arabic 0.84, English 0.82; the 4B model is much weaker in Arabic (0.51).

### Effect of the review fixes

| Run | 4B correct | 4B false abstention | 8B correct | 8B false abstention |
|---|---|---|---|---|
| Plain-text passages (before review) | 0.691 | 0.045 | 0.800 | 0.000 |
| JSON passages + stricter validation (end of M04) | 0.591 | 0.155 | **0.827** | 0.009 |
| + untrusted-link withholding, "do not repeat outdated figures or links" (M05) | – | – | 0.809 | 0.018 |
| + unverified conflicts withheld instead of relabelled (M05 review) | – | – | **0.809** | 0.027 |

The JSON envelope closes an injection path (a document can no longer forge a passage header), and the 8B model handled it well. The 4B model did not: it abstains far more often. A security fix can cost quality on a weaker model, and that has to be measured, not assumed. The JSON format alone also made 8B prefer an FAQ again (Q102) until official passages were ordered first.

After the M05 security changes, 8B lost two questions and gained none (Q033 now abstains; Q102 dropped to partially correct, and after the review it is withheld because it claimed a conflict between the policy and the handbook). McNemar p = 0.5, so the change cannot be told apart from noise. Key-fact accuracy (0.889), abstention accuracy (1.0), leaks (0) and stale values (0) are unchanged. Conflict detection fell from 0.5 to 0, and that number needs explaining: the earlier "detected" Q105 had status `conflict` and two official citations, **but its text said both documents name the CFO and that there is no conflict**. The metric credited a status that the answer itself contradicted. With the current prompt, the model reads the procurement table as the CFO's and answers plainly. Honest conclusion: the 8B model does not reliably detect this conflict. Detecting it needs a deterministic check that compares approval ranges across documents, not more prompt wording (see Limitations).

### Known metric artefacts

- **Conflict status vs. text**: the conflict metric checks status and citations, not whether the text describes a conflict. M04's 0.5 includes one answer that denied the conflict.

- **Q102** is counted as stale: the answer gives the policy's 10 days and says the handbook's 5 days is outdated. The metric sees "5" but cannot tell endorsement from correction (the judge marks it correct).
- **Q101** (history) says maternity leave was 10 weeks before October 2026. The value is right, but it came from the outdated FAQ, not from version 1.0 of the policy: right number, wrong source.

### Judge reliability

The judge is the same model as the 8B generator, so self-preference is possible. Mitigations:

- The judge only sees question, reference and candidate (not the passages), and writes a reason before its verdict.
- 20 random verdicts (10 per model, first run) were checked by hand: all 20 agreed with a human reading.
- The deterministic metrics move in the same direction as the judge (key facts, stale values, grounding).

The judge is strict about omissions: "SAR 450" for "SAR 450 per night away" is `partially_correct`. That depresses the 4B score, which answers tersely.

## Failure analysis

For every failed answer the retrieved context was inspected (`has_evidence` per passage). The evidence was in the context in all cases except one.

| Failure | Questions | Cause | Next step |
|---|---|---|---|
| Conflict not detected | Q107 (en) | **Retrieval**: only the authority matrix is retrieved; the procurement policy is not in the top 6, so there is nothing to conflict with | Hybrid search, query expansion on amounts |
| Rule misapplied | Q030 (both models) | "Receipt required above SAR 100" applied to SAR 80 | Larger model or a reasoning pass; out of scope locally |
| Stale source preferred | Q102 | The FAQ (rank 1) beat the policy (rank 5) despite authority labels | Official passages are now placed first in the context |
| Conflict misstated | Q105, Q106 | Conflict detected, but one side's limit misapplied; Q106 (user without the matrix) names the wrong approver | Larger model; claim-level verification |
| Wrong chunk cited | Q085, Q088 (4B) | Number taken from one chunk, another chunk of the same document cited | Caught by the grounding check (`ungrounded_numbers`) |
| Omitted conditions | Q057, Q071, Q093 | Main fact right, secondary condition missing | Prompt: "include conditions and exceptions" |
| OCR document | Q128 | Answer from the scanned form is incomplete | OCR quality, M02 limitation |

## Limitations

- Three conflict questions and three stale-source questions are too few for strong claims about those categories.
- The judge is a local 8B model. A stronger external judge was not used, because company documents must not leave the network.
- Number grounding does not catch a correct number from the wrong row of a table. Citation accuracy and the judge cover part of that.
- Prompt-injection resistance is measured in [SECURITY.md](SECURITY.md) (attack success 0/16 after the M05 review, with availability cost). The JSON envelope stops boundary forgery, not persuasion inside a passage.
- Conflict detection is left to the model and is unreliable (Q105/Q107). A deterministic check that compares numeric approval ranges across official documents is future work.
- A cited passage supports the answer at document level; individual claims are not verified against spans.
- After an upgrade that adds `document_type`, labels stay `unknown` until sources are resynced and the index reconciled. Answers citing such sources carry `unlabelled_source`.
