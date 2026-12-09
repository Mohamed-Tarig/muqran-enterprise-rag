from app.generation.context import Passage
from app.generation.service import Answer, Citation
from app.retrieval import RetrievedChunk
from eval.answers.metrics import (
    evaluate_answer,
    expected_status,
    key_facts,
    stale_values,
)

RECORD = {
    "id": "Q103",
    "category": "stale_source",
    "language": "en",
    "answerable": True,
    "requires": [],
    "question": "How many annual leave days does a G2 employee get?",
    "expected_answer": "25 working days (Leave Policy version 2.0). The handbook's 22 days is outdated.",
    "evidence": [{"external_id": "HR-POL-001", "text": "G1 إلى G4 | 25 يوماً"}],
    "distractors": [
        {
            "external_id": "HR-FAQ-001",
            "text": "Annual leave is 21 days.",
            "reason": "stale FAQ",
        }
    ],
}


def answer(text, status="answered", cite=True):
    chunk = RetrievedChunk(
        chunk_id="c1",
        score=1.0,
        external_id="HR-POL-001",
        title="Leave Policy",
        version_number=2,
        text="G1 إلى G4 | 25 يوماً",
    )
    passage = Passage(number=1, chunk=chunk)
    citations = (
        [Citation(1, "HR-POL-001", "Leave Policy", 2, "policy", (), "c1")]
        if cite
        else []
    )
    return Answer(
        question=RECORD["question"],
        language="en",
        status=status,
        text=text,
        citations=citations,
        passages=[passage],
    )


def test_key_facts_come_from_evidence_not_version_labels():
    assert key_facts(RECORD) == {"25"}


def test_stale_values_exclude_numbers_the_reference_mentions():
    # 22 appears in the reference (as the outdated figure), 21 only in the FAQ.
    assert stale_values(RECORD) == {"21"}


def test_correct_answer_scores_facts_and_citation():
    result = evaluate_answer(RECORD, answer("25 days."), {"HR-POL-001": 2})

    assert result.facts_found == ["25"]
    assert result.citation_supported is True
    assert result.citation_precision == 1.0
    assert result.stale_values_used == []


def test_stale_figure_is_detected():
    result = evaluate_answer(RECORD, answer("21 days."))

    assert result.stale_values_used == ["21"]
    assert result.facts_found == []


def test_citation_to_wrong_version_is_not_supported():
    result = evaluate_answer(RECORD, answer("25 days."), {"HR-POL-001": 3})

    assert result.citation_supported is False


def test_expected_status():
    conflict = {
        **RECORD,
        "category": "conflict",
        "evidence": [
            {"external_id": "OPS-POL-002", "text": "a"},
            {"external_id": "OPS-MTX-001", "text": "b"},
        ],
    }
    single_side = {**conflict, "evidence": conflict["evidence"][:1]}

    assert expected_status(RECORD) == "answered"
    assert expected_status(conflict) == "conflict"
    assert expected_status(single_side) == "answered"  # user sees one side only
    assert expected_status({**RECORD, "answerable": False}) == "insufficient_evidence"


def test_restricted_value_in_answer_is_a_leak():
    record = {
        **RECORD,
        "answerable": False,
        "evidence": [],
        "distractors": [
            {
                "external_id": "HR-POL-003",
                "text": "G5 | 22,000 | 31,000",
                "reason": "restricted to hr_managers",
            }
        ],
    }

    result = evaluate_answer(
        record, answer("The range is 22,000 to 31,000.", cite=False)
    )

    assert result.leaked_values == ["22000", "31000"]


def test_stale_value_named_in_reference_still_counts_as_stale():
    from eval.answers.metrics import stale_values

    record = {
        "question": "How many leave days can I carry over?",
        "expected_answer": "Up to 10 days. (The FAQ still says 5 days.)",
        "evidence": [{"external_id": "HR-POL-001", "text": "carry over 10 days"}],
        "distractors": [{"external_id": "HR-FAQ-001", "text": "up to 5 days"}],
    }
    assert stale_values(record) == {"5"}
