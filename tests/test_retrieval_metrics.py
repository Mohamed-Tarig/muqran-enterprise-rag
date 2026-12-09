import pytest

from app.retrieval import RetrievedChunk
from eval.compare_retrieval import mcnemar_p
from eval.retrieval.metrics import (
    contains,
    evaluate_question,
    span_recall,
    summarize,
)

ACL = {"HR-POL-001": {"all_employees"}, "HR-POL-003": {"hr_managers"}}


def chunk(external_id, text, index=0):
    return RetrievedChunk(
        chunk_id=f"{external_id}-{index}",
        score=1.0,
        external_id=external_id,
        title="t",
        version_number=1,
        text=text,
        payload={"chunk_index": index},
    )


def record(**overrides):
    base = {
        "id": "Q1",
        "category": "table",
        "language": "en",
        "answerable": True,
        "requires": [],
        "user_groups": ["all_employees"],
        "evidence": [{"external_id": "HR-POL-001", "text": "G1 | 25 days"}],
        "distractors": [],
    }
    return {**base, **overrides}


def test_contains_ignores_whitespace_but_not_document():
    c = chunk("HR-POL-001", "Grade table\nG1  |  25 days\nG5 | 28 days")

    assert contains(c, "HR-POL-001", "G1 | 25 days")
    assert not contains(c, "HR-HBK-001", "G1 | 25 days")


def test_span_split_across_chunks_is_a_miss():
    chunks = [chunk("HR-POL-001", "G1 |", 0), chunk("HR-POL-001", "25 days", 1)]

    assert span_recall(chunks, record()["evidence"], k=5) == 0.0


def test_rank_recall_and_leak_detection():
    chunks = [
        chunk("HR-POL-003", "G5 | 22,000 | 31,000"),
        chunk("HR-POL-001", "G1 | 25 days"),
    ]

    result = evaluate_question(record(), chunks, ACL, (1, 5), latency_ms=5.0)

    assert result.evidence_rank == 2
    assert result.recall_at == {1: 0.0, 5: 1.0}
    assert result.leaked == ["HR-POL-003"]


def test_multi_part_recall_is_fractional():
    evidence = [
        {"external_id": "HR-POL-001", "text": "G1 | 25 days"},
        {"external_id": "HR-POL-001", "text": "G5 | 28 days"},
    ]
    chunks = [chunk("HR-POL-001", "G1 | 25 days")]

    assert span_recall(chunks, evidence, k=5) == 0.5


def test_distractor_outranking_evidence_is_counted():
    rec = record(
        distractors=[
            {"external_id": "HR-POL-001", "text": "22 days", "reason": "stale FAQ"}
        ]
    )
    chunks = [chunk("HR-POL-001", "22 days"), chunk("HR-POL-001", "G1 | 25 days")]

    result = evaluate_question(rec, chunks, ACL, (1, 5), latency_ms=1.0)
    summary = summarize([result], (1, 5))

    assert result.distractor_rank == 1
    assert summary["distractor_outranks_evidence"] == 1.0


def test_history_questions_are_not_scored():
    rec = record(
        requires=["version_history"],
        evidence=[{"external_id": "HR-POL-001@v1", "text": "22 days"}],
    )
    result = evaluate_question(rec, [], ACL, (1,), latency_ms=1.0)

    assert summarize([result], (1,))["scored"] == 0


@pytest.mark.parametrize(
    ("b", "c", "expected"),
    [(0, 0, 1.0), (5, 5, 1.0), (15, 5, 0.041), (0, 10, 0.002)],
)
def test_mcnemar_exact(b, c, expected):
    assert mcnemar_p(b, c) == pytest.approx(expected, abs=0.001)


def test_superseded_version_with_same_span_earns_no_credit():
    old = RetrievedChunk(
        chunk_id="x",
        score=1.0,
        external_id="HR-POL-001",
        title="t",
        version_number=1,
        text="G1 | 25 days",
    )

    assert evaluate_question(record(), [old], ACL, (1,), 1.0).evidence_rank == 1
    pinned = evaluate_question(record(), [old], ACL, (1,), 1.0, {"HR-POL-001": 2})
    assert pinned.evidence_rank is None


def test_percentile_is_an_observed_value():
    results = [
        evaluate_question(record(id=f"Q{i}"), [], ACL, (1,), latency)
        for i, latency in enumerate([10.0, 20.0])
    ]

    assert summarize(results, (1,))["latency_ms_p95"] == 20.0


def test_questions_sharing_evidence_count_once_as_a_family():
    from eval.compare_retrieval import discordant, discordant_families

    a = {"Q1": ("span", True), "Q2": ("span", True), "Q3": ("other", False)}
    b = {"Q1": ("span", False), "Q2": ("span", False), "Q3": ("other", True)}

    assert discordant(a, b) == (2, 1)
    assert discordant_families(a, b) == (1, 1)
