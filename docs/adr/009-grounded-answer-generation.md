# ADR-009 — Grounded Answer Generation

Status: Accepted | Milestone 04

## Context

Retrieval returns the right evidence in the top 5 for 97% of questions (see [RETRIEVAL.md](../RETRIEVAL.md)). Turning that evidence into an answer an employee can act on raises new risks:

- the model answers from memory, or invents a number;
- it cites nothing, or cites a passage it was never shown;
- it prefers an outdated FAQ over the policy, because both look equally relevant;
- it silently picks one side when two official documents disagree;
- it answers when it should say "not covered".

Generation runs on a local 4–8B model (RTX 3060, 12 GB). Small models follow instructions less reliably, so guarantees cannot depend on the prompt alone.

## Decision

### Structured output

The model returns JSON constrained by a schema (Ollama `format`): `status` ∈ {`answered`, `conflict`, `insufficient_evidence`}, `answer`, and `citations` (passage numbers). There is no free text to parse, so a citation cannot be lost in the wording.

### Authority-labelled context

Each passage carries a header: title, document ID and version, **document type**, authority level, and effective date. For example:

```text
[1] سياسة الإجازات | HR-POL-001 v2 | type: policy (official) | effective: 2026-10-01
```

`document_type` is source metadata (a SharePoint-style content type). It is stored on `documents` and mirrored into the Qdrant payload. The prompt ranks official > guidance > summary (handbook, FAQ). It defines a **conflict** as two *official* documents in effect that disagree. In that case the model must report both sides instead of choosing one.

In an early test, the same 4B model answered the leave question with the outdated handbook figure (22 days) without labels, and with the policy figure (25 days) with labels. The model can only respect source authority if the system tells it which source is which.

### Guarantees enforced in code (`AnswerService`)

| Guarantee | Mechanism |
|---|---|
| No evidence, no LLM call | Empty retrieval (including everything filtered out by permissions) returns a fixed "not found" message |
| Citations refer to shown passages | Citation numbers are validated, and unknown ones are dropped and flagged |
| No uncited answers | An `answered` or `conflict` result without a valid citation is replaced by "not found" (`uncited_answer_suppressed`) |
| Numbers are grounded | Every number in the answer must appear in a cited passage (header included) or in the question. Otherwise the answer is flagged `ungrounded_numbers` |
| Bounded generation | `num_predict` caps the output, and a timeout or backend error degrades to "not found" instead of an error |
| Language | The question's language is detected, and the prompt asks for an answer in that language |

### Untrusted content

Passages are presented as data. The prompt tells the model to ignore instructions inside them. This is a first layer only. Injection testing is planned for the security milestone.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Free-text answers with `[1]` markers | Small models drop or invent markers, and parsing becomes heuristic |
| Rerank sources by type before the LLM (drop FAQs when a policy is retrieved) | Simple and strong, but hides information. The FAQ may cover cases the policy does not. Kept as an option if the labels prove insufficient |
| Second LLM call to verify faithfulness | Doubles latency on a single GPU. Deterministic number grounding covers the most damaging error (a wrong amount or deadline) at no cost |
| Hosted frontier model | Better instruction following, but company documents would leave the network. The provider interface (`ChatModel`) allows it later, behind a data-classification decision |

## Consequences

- Answer quality is bounded by the local model. The end-to-end evaluation compares models instead of assuming.
- Suppressing uncited answers trades recall for trust. That cost is measured as the false abstention rate.
- Number grounding is a check, not a proof. A correct number from the wrong row passes it. Citation accuracy and the judge cover that.

## Outcome (2026-12-09)

Measured on 110 answerable and 18 unanswerable questions (details in [GENERATION.md](../GENERATION.md)):

- `qwen3:8b` is the default generator: judge correctness 0.80 vs 0.69 for `qwen3:4b` (McNemar p = 0.012), no false abstentions, no stale values, 1.4 s p50.
- All unanswerable and restricted questions abstained for both models, with zero answer leaks.
- Authority labels were enough for the 8B model on stale sources; reranking by document type stays unused.
- The one missed conflict is a retrieval gap (the second document is not retrieved), not a generation failure.
