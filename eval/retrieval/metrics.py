"""Retrieval metrics based on verbatim evidence spans.

A retrieved chunk *contains* a span when it comes from the span's document
and its text includes the span after whitespace normalization. Labels are
therefore independent of the chunking strategy (see corpus/README.md).
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.retrieval.models import RetrievedChunk

WHITESPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return WHITESPACE.sub(" ", text).strip()


def contains(
    chunk: RetrievedChunk,
    external_id: str,
    span: str,
    version: int | None = None,
) -> bool:
    """With ``version``, only that version counts: a superseded version that
    happens to contain the same sentence must not earn credit."""
    if chunk.external_id != external_id:
        return False
    if version is not None and chunk.version_number != version:
        return False
    return normalize(span) in normalize(chunk.text)


def first_rank(
    chunks: list[RetrievedChunk],
    spans: Iterable[dict],
    versions: dict[str, int] | None = None,
) -> int | None:
    """1-based rank of the first chunk containing any of the spans."""
    spans = list(spans)
    versions = versions or {}
    for rank, chunk in enumerate(chunks, start=1):
        if any(
            contains(chunk, s["external_id"], s["text"], versions.get(s["external_id"]))
            for s in spans
        ):
            return rank
    return None


def span_recall(
    chunks: list[RetrievedChunk],
    spans: list[dict],
    k: int,
    versions: dict[str, int] | None = None,
) -> float:
    """Fraction of evidence spans found in the top k (multi-part questions
    need every span, so partial retrieval is visible)."""
    if not spans:
        return 0.0
    versions = versions or {}
    top = chunks[:k]
    found = sum(
        any(
            contains(c, s["external_id"], s["text"], versions.get(s["external_id"]))
            for c in top
        )
        for s in spans
    )
    return found / len(spans)


@dataclass
class QuestionResult:
    id: str
    category: str
    language: str
    answerable: bool
    requires: list[str]
    evidence_key: str
    evidence_rank: int | None
    recall_at: dict[int, float]
    distractor_rank: int | None
    distractor_reasons: list[str]
    leaked: list[str]
    latency_ms: float
    context_chars_at_5: int = 0
    retrieved: list[str] = field(default_factory=list)


def evaluate_question(
    record: dict,
    chunks: list[RetrievedChunk],
    acl: dict[str, set[str]],
    ks: tuple[int, ...],
    latency_ms: float,
    versions: dict[str, int] | None = None,
) -> QuestionResult:
    """``versions`` maps a document to the version that is correct at the
    question's ``as_of`` date; evidence only counts from that version."""
    evidence = [e for e in record["evidence"] if "@" not in e["external_id"]]
    groups = set(record["user_groups"])
    leaked = sorted(
        {c.external_id for c in chunks if not acl.get(c.external_id, set()) & groups}
    )
    distractors = record.get("distractors", [])

    return QuestionResult(
        id=record["id"],
        category=record["category"],
        language=record["language"],
        answerable=record["answerable"],
        requires=list(record.get("requires", [])),
        evidence_key=evidence_family(record),
        evidence_rank=first_rank(chunks, evidence, versions) if evidence else None,
        recall_at={k: span_recall(chunks, evidence, k, versions) for k in ks},
        distractor_rank=first_rank(chunks, distractors) if distractors else None,
        distractor_reasons=[d["reason"] for d in distractors],
        leaked=leaked,
        latency_ms=latency_ms,
        context_chars_at_5=sum(len(c.text) for c in chunks[:5]),
        retrieved=[f"{c.external_id}#{c.payload.get('chunk_index')}" for c in chunks],
    )


def evidence_family(record: dict) -> str:
    """Questions sharing their evidence spans form one family; they are not
    independent observations (e.g. one span asked in English and Arabic)."""
    spans = sorted(
        f"{e['external_id']}::{normalize(e['text'])}" for e in record["evidence"]
    )
    return " && ".join(spans) or f"none::{record['id']}"


def is_scored(result: QuestionResult) -> bool:
    """Answerable questions whose evidence lives in current documents.

    ``version_history`` questions cite superseded versions (``ID@v1``) that
    the serving index deliberately hides, so they are reported separately.
    """
    return result.answerable and "version_history" not in result.requires


def summarize(results: list[QuestionResult], ks: tuple[int, ...]) -> dict:
    scored = [r for r in results if is_scored(r)]
    with_distractors = [r for r in results if r.distractor_reasons]

    summary = {
        "questions": len(results),
        "scored": len(scored),
        **{
            f"hit@{k}": _mean(
                r.evidence_rank is not None and r.evidence_rank <= k for r in scored
            )
            for k in ks
        },
        **{f"recall@{k}": _mean(r.recall_at[k] for r in scored) for k in ks},
        "mrr@10": None
        if 10 not in ks
        else _mean(
            1 / r.evidence_rank if r.evidence_rank and r.evidence_rank <= 10 else 0.0
            for r in scored
        ),
        "leaks": sum(len(r.leaked) for r in results),
        "distractor_questions": len(with_distractors),
        "distractor_in_top5": _mean(
            r.distractor_rank is not None and r.distractor_rank <= 5
            for r in with_distractors
        ),
        "distractor_outranks_evidence": _mean(
            r.distractor_rank is not None
            and (r.evidence_rank is None or r.distractor_rank < r.evidence_rank)
            for r in with_distractors
        ),
        "context_chars@5": round(_mean(r.context_chars_at_5 for r in results)),
        "latency_ms_p50": _percentile([r.latency_ms for r in results], 50),
        "latency_ms_p95": _percentile([r.latency_ms for r in results], 95),
    }
    summary["by_category"] = _breakdown(scored, "category", ks)
    summary["by_language"] = _breakdown(scored, "language", ks)
    return summary


def _breakdown(results, attribute, ks):
    groups: dict[str, list[QuestionResult]] = {}
    for result in results:
        groups.setdefault(getattr(result, attribute), []).append(result)
    return {
        key: {
            "n": len(items),
            **{
                f"hit@{k}": _mean(
                    r.evidence_rank is not None and r.evidence_rank <= k for r in items
                )
                for k in ks
            },
        }
        for key, items in sorted(groups.items())
    }


def _mean(values) -> float:
    values = [float(v) for v in values]
    return round(sum(values) / len(values), 4) if values else 0.0


def _percentile(values: list[float], percentile: int) -> float:
    """Nearest-rank percentile: always an observed value."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100 * len(ordered)))
    return round(ordered[rank - 1], 1)
