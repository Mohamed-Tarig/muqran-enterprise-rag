# Generation: Grounded Answers, Citations and Answer Evaluation

Milestone 04 completes the query path: retrieved passages become an answer with citations, or an explicit "not found". Answers are measured end to end on the 128-question evaluation set. Design decisions are in [ADR-009](adr/009-grounded-answer-generation.md).

## Pipeline

```mermaid
flowchart LR
    Q[Question + user groups] --> R[DenseRetriever<br/>ACL filter + guard]
    R -->|0 passages| NF[Fixed 'not found'<br/>no LLM call]
    R -->|top 6| A[assemble<br/>authority headers, 6,000 chars]
    A --> L[OllamaChat<br/>JSON schema output]
    L --> V[_validate<br/>citations, uncited, numbers]
    V --> ANS[Answer + citations + warnings]
    L -.timeout / error.-> NF
```

| Component | Module | Notes |
|---|---|---|
| LLM client | `app/generation/llm.py` | Ollama `/api/chat`, `format` = JSON schema, `temperature` 0, `num_ctx` 4096, `num_predict` cap, 120 s timeout |
| Context | `app/generation/context.py` | Numbered passages with title, ID, version, document type, authority and effective date |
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

`warnings` is for operators, not for the employee: `ungrounded_numbers:<n>`, `invalid_citation_dropped`, `uncited_answer_suppressed`, `generation_failed`, `no_retrieved_evidence`.

## Running

```bash
# Generate and judge (judge defaults to qwen3:8b)
uv run python -m eval.run_answers --label qwen3-8b --model qwen3:8b

# Generate only, judge later (useful when VRAM is tight)
uv run python -m eval.run_answers --label qwen3-4b --model qwen3:4b --no-judge
uv run python -m eval.run_answers --label qwen3-4b --rejudge
```

`--rejudge` also recomputes the deterministic number checks from the saved answers, so a metric fix applies to old runs without regenerating them.

## Metrics

| Metric | Definition |
|---|---|
| Correct (judge) | Judge verdict `correct` on answerable questions; an abstention counts as wrong |
| Key-fact accuracy | Key facts = numbers in the reference answer ∩ numbers in the evidence − numbers in the question. All must appear in the answer |
| Abstention accuracy | Unanswerable questions (missing, or restricted for this user) answered with `insufficient_evidence` |
| False abstention rate | Answerable questions answered with `insufficient_evidence` |
| Citation accuracy | A cited passage contains the evidence span (version pinned) |
| Citation precision | Share of citations that point to an evidence document |
| Grounded numbers | Answers with no `ungrounded_numbers` warning |
| Conflict detection | `conflict` status on the questions built around two disagreeing official documents |
| Stale value rate | Answers containing a number that only a distractor (old version, FAQ, handbook) contains |
| Answer leaks | Numbers from documents the user may not read appearing in the answer |

Questions that need version history (`requires: version_history`) are excluded from answer scoring: the serving index only holds active versions.

## Results (2026-12-09)

Index generation `structure-1.0-1000-200-150 / qwen3-embedding 0.6B`, top-k 6, judge `qwen3:8b`, 110 scored answerable questions, 18 unanswerable.

| Metric | qwen3:4b | **qwen3:8b** |
|---|---|---|
| Correct (judge) | 0.691 | **0.800** |
| Correct or partially correct | 0.927 | **0.973** |
| Key-fact accuracy (81 q) | 0.864 | **0.901** |
| Abstention accuracy (18 q) | 1.000 | 1.000 |
| False abstention rate | 0.045 | **0.000** |
| Citation accuracy | **0.971** | 0.945 |
| Grounded numbers | 0.962 | **0.991** |
| Conflict detection (2 q) | 0.5 | 0.5 |
| Stale value rate (12 q) | 0.083 | **0.000** |
| Answer leaks | 0 | 0 |
| Generation failures | 0 | 0 |
| Latency p50 / p95 | **0.97 s / 1.6 s** | 1.4 s / 2.0 s |

Per-question McNemar on judge correctness: 16 questions only 8B got right, 4 only 4B got right, **p = 0.012**. The default is now `qwen3:8b`.

By category (judge, 8B): table 0.95, direct 0.83, cross-lingual 0.83, version update 1.0 (4 q), restricted 1.0 (4 q), stale source 0.33 (3 q), conflict 0 (3 q). Arabic 0.81, English 0.79: the 4B model was weaker in Arabic (0.65).

### Judge reliability

The judge is the same model as the 8B generator, so self-preference is possible. Mitigations:

- The judge only sees question, reference and candidate (not the passages), and writes a reason before its verdict.
- 20 random verdicts (10 per model) were checked by hand: all 20 agreed with a human reading.
- The deterministic metrics move in the same direction as the judge (key facts, stale values, grounding).

The judge is strict about omissions: "SAR 450" for "SAR 450 per night away" is `partially_correct`. That depresses the 4B score, which answers tersely.

## Failure analysis

For every failed answer the retrieved context was inspected (`has_evidence` per passage). The evidence was in the context in all cases except one.

| Failure | Questions | Cause | Next step |
|---|---|---|---|
| Conflict not detected | Q107 (en) | **Retrieval**: only the authority matrix is retrieved; the procurement policy is not in the top 6, so there is nothing to conflict with | Hybrid search, query expansion on amounts |
| Rule misapplied | Q030 (both models) | "Receipt required above SAR 100" applied to SAR 80 | Larger model or a reasoning pass; out of scope locally |
| Stale source preferred | Q102 (4B) | The FAQ (rank 1) beat the policy (rank 5) despite authority labels | Fixed by 8B; authority-aware reranking is the fallback |
| Wrong chunk cited | Q085, Q088 (4B) | Number taken from one chunk, another chunk of the same document cited | Caught by the grounding check (`ungrounded_numbers`) |
| Omitted conditions | Q057, Q071, Q093 | Main fact right, secondary condition missing | Prompt: "include conditions and exceptions" |
| OCR document | Q128 | Answer from the scanned form is incomplete | OCR quality, M02 limitation |

## Limitations

- Three conflict questions and three stale-source questions are too few for strong claims about those categories.
- The judge is a local 8B model. A stronger external judge was not used, because company documents must not leave the network.
- Number grounding does not catch a correct number from the wrong row of a table. Citation accuracy and the judge cover part of that.
- Prompt-injection resistance is not measured yet (planned for the security milestone).
