import pytest

from app.generation.context import assemble, authority
from app.generation.llm import Completion
from app.generation.prompts import build_messages
from app.generation.service import AnswerService
from app.generation.validation import detect_language, numbers, ungrounded_numbers
from app.retrieval import RetrievedChunk


def chunk(external_id, text, document_type="policy", index=0):
    return RetrievedChunk(
        chunk_id=f"{external_id}-{index}",
        score=0.9,
        external_id=external_id,
        title="Leave Policy",
        version_number=2,
        text=text,
        section_path=("Leave Policy", "Entitlement"),
        document_type=document_type,
        effective_from="2026-10-01T00:00:00+03:00",
    )


class FakeRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def retrieve(self, query, user_groups, top_k):
        self.calls.append((query, tuple(user_groups), top_k))
        return self.chunks[:top_k]


class FakeLLM:
    model = "fake-llm"

    def __init__(self, data):
        self.data = data
        self.messages = None

    def complete_json(self, messages, schema):
        self.messages = messages
        return Completion(self.data, self.model, 100, 20, 5.0)


POLICY = chunk("HR-POL-001", "G1 to G4 | 25 days\nG5 to G6 | 28 days")
FAQ = chunk("HR-FAQ-001", "Annual leave is 22 days.", document_type="faq", index=1)


def service(chunks, data):
    llm = FakeLLM(data)
    return AnswerService(FakeRetriever(chunks), llm), llm


def test_no_evidence_abstains_without_calling_llm():
    svc, llm = service([], {"status": "answered", "answer": "x", "citations": [1]})

    answer = svc.answer("How many leave days?", ["all_employees"])

    assert answer.status == "insufficient_evidence"
    assert llm.messages is None
    assert "no_retrieved_evidence" in answer.warnings


def test_answer_with_valid_citation_is_returned():
    svc, _ = service(
        [POLICY, FAQ],
        {"status": "answered", "answer": "25 days.", "citations": [1]},
    )

    answer = svc.answer("How many leave days for G3?", ["all_employees"])

    assert answer.status == "answered"
    assert [c.external_id for c in answer.citations] == ["HR-POL-001"]
    assert answer.warnings == []


def test_uncited_answer_is_suppressed():
    svc, _ = service(
        [POLICY], {"status": "answered", "answer": "25 days.", "citations": []}
    )

    answer = svc.answer("How many leave days?", ["all_employees"])

    assert answer.status == "insufficient_evidence"
    assert "uncited_answer_suppressed" in answer.warnings
    assert answer.citations == []


def test_citations_outside_shown_passages_are_dropped():
    svc, _ = service(
        [POLICY], {"status": "answered", "answer": "25 days.", "citations": [1, 7]}
    )

    answer = svc.answer("How many leave days?", ["all_employees"])

    assert [c.number for c in answer.citations] == [1]
    assert "invalid_citation_dropped" in answer.warnings


def test_number_missing_from_cited_passages_is_flagged():
    svc, _ = service(
        [POLICY, FAQ], {"status": "answered", "answer": "22 days.", "citations": [1]}
    )

    answer = svc.answer("How many leave days for G3?", ["all_employees"])

    assert "ungrounded_numbers:22" in answer.warnings


def test_abstention_clears_citations():
    svc, _ = service(
        [POLICY],
        {"status": "insufficient_evidence", "answer": "", "citations": [1]},
    )

    answer = svc.answer("Is there pet insurance?", ["all_employees"])

    assert answer.citations == []
    assert answer.text  # a fallback message is always shown


def test_arabic_question_requests_arabic_answer():
    svc, llm = service(
        [POLICY], {"status": "answered", "answer": "25", "citations": [1]}
    )

    svc.answer("كم يوم إجازة؟", ["all_employees"])

    assert "Answer in Arabic" in llm.messages[0]["content"]


def test_prompt_labels_source_authority_and_version():
    messages = build_messages("q", assemble([POLICY, FAQ], 6000), "en")
    user = messages[1]["content"]

    assert "[1] Leave Policy | HR-POL-001 v2 | type: policy (official)" in user
    assert "type: faq (summary (may be outdated))" in user
    assert "effective: 2026-10-01" in user


def test_context_budget_keeps_best_chunk():
    big = chunk("HR-POL-001", "x" * 5000)

    passages = assemble([big, POLICY, FAQ], max_chars=1000)

    assert [p.chunk.external_id for p in passages] == ["HR-POL-001"]


@pytest.mark.parametrize(
    ("document_type", "level"),
    [
        ("policy", "official"),
        ("guide", "guidance"),
        ("faq", "summary (may be outdated)"),
        (None, "unknown"),
    ],
)
def test_authority_levels(document_type, level):
    assert authority(document_type) == level


def test_numbers_normalize_arabic_digits_and_separators():
    assert numbers("SAR 1,000 و ٢٥ يوماً و 10%") == {"1000", "25", "10"}
    assert numbers("grade G3 and error E-403") == {"403"}


def test_numbers_from_question_are_allowed():
    assert (
        ungrounded_numbers("A SAR 70,000 contract", [], "Who approves SAR 70,000?")
        == set()
    )


def test_language_detection():
    assert detect_language("كم يوم إجازة لموظف G3؟") == "ar"
    assert detect_language("How many days?") == "en"


def test_document_ids_and_section_numbers_are_not_ungrounded():
    svc, _ = service(
        [POLICY],
        {
            "status": "answered",
            "answer": "25 days, per HR-POL-001 v2, section Entitlement.",
            "citations": [1],
        },
    )

    assert svc.answer("How many days?", ["all_employees"]).warnings == []


def test_generation_failure_degrades_to_abstention():
    from app.generation.llm import GenerationError

    class BrokenLLM:
        model = "broken"

        def complete_json(self, messages, schema):
            raise GenerationError("timed out")

    svc = AnswerService(FakeRetriever([POLICY]), BrokenLLM())
    answer = svc.answer("How many days?", ["all_employees"])

    assert answer.status == "insufficient_evidence"
    assert answer.warnings[0].startswith("generation_failed")
