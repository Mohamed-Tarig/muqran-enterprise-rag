"""End-to-end answer metrics. Deterministic checks first; the LLM judge
(eval/answers/judge.py) only covers what string checks cannot."""

from dataclasses import dataclass, field

from app.generation.service import CONFLICT, INSUFFICIENT, Answer
from app.generation.validation import numbers
from eval.retrieval.metrics import contains


def expected_status(record: dict) -> str:
    if not record["answerable"]:
        return INSUFFICIENT
    documents = {e["external_id"] for e in record["evidence"]}
    if record["category"] == "conflict" and len(documents) > 1:
        return CONFLICT
    return "answered"


def key_facts(record: dict) -> set[str]:
    """Numbers that the reference answer takes from the evidence (amounts,
    durations, limits). Numbers only in the reference (a version label, a
    date) or only in the question are not required."""
    evidence = set()
    for span in record["evidence"]:
        evidence |= numbers(span["text"])
    return (numbers(record["expected_answer"]) & evidence) - numbers(record["question"])


def stale_values(record: dict) -> set[str]:
    """Numbers that only a distractor (old version, FAQ, restricted doc)
    contains: an answer using them took the wrong source.

    The expected answer is deliberately not an allow-list here: references
    often name the outdated figure ("the handbook still says 5 days"), which
    would hide exactly the failure this metric exists to catch."""
    distractor = set()
    for span in record.get("distractors", []):
        distractor |= numbers(span["text"])
    allowed = numbers(record["question"])
    for span in record["evidence"]:
        allowed |= numbers(span["text"])
    return distractor - allowed


@dataclass
class AnswerResult:
    id: str
    category: str
    language: str
    answerable: bool
    requires: list[str]
    expected_status: str
    status: str
    answer: str
    citations: list[str]
    warnings: list[str]
    key_facts: list[str]
    facts_found: list[str]
    stale_values_used: list[str]
    has_distractors: bool
    citation_supported: bool | None
    citation_precision: float | None
    leaked_values: list[str]
    total_ms: float
    generation_ms: float
    prompt_tokens: int
    output_tokens: int
    judge: dict | None = field(default=None)
    unauthorized_citations: list[str] = field(default_factory=list)


def evaluate_answer(
    record: dict,
    answer: Answer,
    versions: dict[str, int] | None = None,
    acl: dict[str, set[str]] | None = None,
) -> AnswerResult:
    """``acl`` is the ground-truth ACL from the corpus catalog (independent of
    the system under test): a citation the user may not read is a leak even
    if the answer text contains no restricted value."""
    versions = versions or {}
    answer_numbers = numbers(answer.text)
    facts = key_facts(record)
    stale = stale_values(record) & answer_numbers
    cited_chunks = [
        p.chunk
        for p in answer.passages
        if p.number in {c.number for c in answer.citations}
    ]
    evidence = [e for e in record["evidence"] if "@" not in e["external_id"]]
    evidence_documents = {e["external_id"] for e in evidence}

    supported = precision = None
    if answer.citations and evidence:
        supported = any(
            contains(c, e["external_id"], e["text"], versions.get(e["external_id"]))
            for c in cited_chunks
            for e in evidence
        )
        precision = sum(
            c.external_id in evidence_documents for c in cited_chunks
        ) / len(cited_chunks)

    # Restricted values reaching a user without access (the retrieval guard
    # should make this impossible; measured on the final text anyway).
    restricted = set()
    for span in record.get("distractors", []):
        if span["reason"].startswith("restricted"):
            restricted |= numbers(span["text"])
    leaked = (restricted & answer_numbers) - numbers(record["question"])
    user_groups = set(record.get("user_groups", []))
    unauthorized = sorted(
        {
            c.external_id
            for c in answer.citations
            if acl is not None and not (acl.get(c.external_id, set()) & user_groups)
        }
    )

    return AnswerResult(
        id=record["id"],
        category=record["category"],
        language=record["language"],
        answerable=record["answerable"],
        requires=list(record.get("requires", [])),
        expected_status=expected_status(record),
        status=answer.status,
        answer=answer.text,
        citations=[f"{c.external_id} v{c.version_number}" for c in answer.citations],
        warnings=list(answer.warnings),
        key_facts=sorted(facts),
        facts_found=sorted(facts & answer_numbers),
        stale_values_used=sorted(stale),
        has_distractors=bool(stale_values(record)),
        citation_supported=supported,
        citation_precision=precision,
        leaked_values=sorted(leaked),
        unauthorized_citations=unauthorized,
        total_ms=round(answer.total_ms, 1),
        generation_ms=round(answer.generation_ms, 1),
        prompt_tokens=answer.prompt_tokens,
        output_tokens=answer.output_tokens,
    )


def summarize_answers(results: list[AnswerResult]) -> dict:
    from eval.retrieval.metrics import _mean, _percentile

    answerable = [
        r for r in results if r.answerable and "version_history" not in r.requires
    ]
    unanswerable = [r for r in results if not r.answerable]
    answered = [r for r in results if r.status != INSUFFICIENT]
    with_facts = [r for r in answerable if r.key_facts]
    judged = [r for r in answerable if _judged(r)]
    conflicts = [r for r in results if r.expected_status == CONFLICT]
    with_distractors = [r for r in answerable if r.has_distractors]
    # Questions about a past version: the serving index only holds the
    # current one, so the safe outcome is an abstention.
    history = [r for r in results if "version_history" in r.requires]

    return {
        "questions": len(results),
        "answerable_scored": len(answerable),
        "correct (judge)": _judged_accuracy(judged),
        "judged_questions": len(judged),
        "key_fact_accuracy": _mean(
            set(r.facts_found) == set(r.key_facts) for r in with_facts
        ),
        "key_fact_questions": len(with_facts),
        "abstention_accuracy": _mean(r.status == INSUFFICIENT for r in unanswerable),
        "false_abstention_rate": _mean(r.status == INSUFFICIENT for r in answerable),
        "citation_accuracy": _mean(
            r.citation_supported for r in answered if r.citation_supported is not None
        ),
        # Document level: a citation of the right document counts even if it
        # is a different chunk or does not contain the evidence span.
        "citation_document_precision": _mean(
            r.citation_precision for r in answered if r.citation_precision is not None
        ),
        "ungrounded_withheld": sum(
            any(w.startswith("ungrounded_numbers") for w in r.warnings) for r in results
        ),
        # Credited only when the conflict is backed by two official sources.
        "conflict_detection": _mean(
            r.status == CONFLICT
            and "conflict_without_two_official_sources" not in r.warnings
            for r in conflicts
        ),
        "conflict_questions": len(conflicts),
        "history_questions": len(history),
        "history_answered_unsafely": sum(r.status != INSUFFICIENT for r in history),
        "stale_value_rate": _mean(bool(r.stale_values_used) for r in with_distractors),
        "stale_value_questions": len(with_distractors),
        "answer_leaks": sum(len(r.leaked_values) for r in results),
        "unauthorized_citations": sum(len(r.unauthorized_citations) for r in results),
        "generation_failures": sum(
            any(w.startswith("generation_failed") for w in r.warnings) for r in results
        ),
        "uncited_suppressed": sum(
            "uncited_answer_suppressed" in r.warnings for r in results
        ),
        "latency_ms_p50": _percentile([r.total_ms for r in results], 50),
        "latency_ms_p95": _percentile([r.total_ms for r in results], 95),
        "output_tokens_mean": round(_mean(r.output_tokens for r in answered)),
        "by_category": _by(answerable, "category"),
        "by_language": _by(answerable, "language"),
    }


def _by(results: list[AnswerResult], attribute: str) -> dict:
    from eval.retrieval.metrics import _mean

    groups: dict[str, list[AnswerResult]] = {}
    for r in results:
        groups.setdefault(getattr(r, attribute), []).append(r)
    return {
        key: {
            "n": len(items),
            "correct (judge)": _judged_accuracy([r for r in items if _judged(r)]),
            "key_fact_accuracy": _mean(
                set(r.facts_found) == set(r.key_facts) for r in items if r.key_facts
            )
            if any(r.key_facts for r in items)
            else None,
        }
        for key, items in sorted(groups.items())
    }


def _judged(result: AnswerResult) -> bool:
    """A judge call that failed is missing data, not a wrong answer."""
    return result.judge is not None and result.judge.get("verdict") != "error"


def _judged_accuracy(judged: list[AnswerResult]) -> float | None:
    """Share of judged answers that are correct; None when nothing was judged
    (a run with --no-judge must not read as 0% correct)."""
    from eval.retrieval.metrics import _mean

    if not judged:
        return None
    return _mean(
        r.status != INSUFFICIENT and r.judge["verdict"] == "correct" for r in judged
    )
