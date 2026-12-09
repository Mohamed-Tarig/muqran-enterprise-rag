import time
from dataclasses import dataclass, field

from app.generation.context import Passage, assemble
from app.generation.llm import ChatModel, GenerationError
from app.generation.prompts import ANSWER_SCHEMA, build_messages
from app.generation.validation import detect_language, ungrounded_numbers

ANSWERED = "answered"
CONFLICT = "conflict"
INSUFFICIENT = "insufficient_evidence"

NOT_FOUND = {
    "ar": "لم أجد في المستندات المتاحة لك ما يجيب عن هذا السؤال.",
    "en": "I couldn't find this in the documents available to you.",
}


@dataclass(frozen=True)
class Citation:
    number: int
    external_id: str
    title: str
    version_number: int
    document_type: str | None
    section: tuple[str, ...]
    chunk_id: str


@dataclass
class Answer:
    question: str
    language: str
    status: str
    text: str
    citations: list[Citation]
    passages: list[Passage] = field(repr=False)
    warnings: list[str] = field(default_factory=list)
    model: str | None = None
    retrieval_ms: float = 0.0
    generation_ms: float = 0.0
    prompt_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_ms(self) -> float:
        return self.retrieval_ms + self.generation_ms


class AnswerService:
    """Retrieve, assemble context, generate, then validate.

    Guarantees enforced in code, not left to the model:
    - no retrieved evidence -> abstain without calling the LLM;
    - citations must point at passages actually shown to the model;
    - an answer with no valid citation is not shown (abstain instead);
    - numbers absent from the cited passages are flagged.
    """

    def __init__(
        self, retriever, llm: ChatModel, top_k: int = 6, context_chars: int = 6000
    ):
        self.retriever = retriever
        self.llm = llm
        self.top_k = top_k
        self.context_chars = context_chars

    def answer(self, question: str, user_groups: list[str]) -> Answer:
        language = detect_language(question)

        started = time.perf_counter()
        chunks = self.retriever.retrieve(question, user_groups, self.top_k)
        retrieval_ms = (time.perf_counter() - started) * 1000

        passages = assemble(chunks, self.context_chars)
        if not passages:
            return Answer(
                question=question,
                language=language,
                status=INSUFFICIENT,
                text=NOT_FOUND[language],
                citations=[],
                passages=[],
                warnings=["no_retrieved_evidence"],
                retrieval_ms=retrieval_ms,
            )

        try:
            completion = self.llm.complete_json(
                build_messages(question, passages, language), ANSWER_SCHEMA
            )
        except GenerationError as exc:
            # Degrade safely: no answer rather than an error page or a guess.
            return Answer(
                question=question,
                language=language,
                status=INSUFFICIENT,
                text=NOT_FOUND[language],
                citations=[],
                passages=passages,
                warnings=[f"generation_failed: {exc}"[:200]],
                retrieval_ms=retrieval_ms,
            )

        result = Answer(
            question=question,
            language=language,
            status=completion.data.get("status", INSUFFICIENT),
            text=(completion.data.get("answer") or "").strip(),
            citations=[],
            passages=passages,
            model=completion.model,
            retrieval_ms=retrieval_ms,
            generation_ms=completion.latency_ms,
            prompt_tokens=completion.prompt_tokens,
            output_tokens=completion.output_tokens,
        )
        self._validate(result, completion.data.get("citations") or [])
        return result

    def _validate(self, result: Answer, cited: list) -> None:
        by_number = {p.number: p for p in result.passages}
        valid = list(dict.fromkeys(n for n in cited if n in by_number))
        if len(valid) != len(cited):
            result.warnings.append("invalid_citation_dropped")

        if result.status not in (ANSWERED, CONFLICT, INSUFFICIENT):
            result.warnings.append("unknown_status")
            result.status = INSUFFICIENT

        if result.status == INSUFFICIENT:
            result.citations = []
            result.text = result.text or NOT_FOUND[result.language]
            return

        if not valid:
            # An uncited claim cannot be verified by the employee: abstain.
            result.warnings.append("uncited_answer_suppressed")
            result.status = INSUFFICIENT
            result.text = NOT_FOUND[result.language]
            return

        result.citations = [_citation(by_number[n]) for n in valid]
        # Rendered passages include the header (document ID, version,
        # section number), which answers legitimately quote.
        unsupported = ungrounded_numbers(
            result.text,
            [by_number[n].render() for n in valid],
            result.question,
        )
        if unsupported:
            result.warnings.append(
                "ungrounded_numbers:" + ",".join(sorted(unsupported))
            )


def _citation(passage: Passage) -> Citation:
    c = passage.chunk
    return Citation(
        number=passage.number,
        external_id=c.external_id,
        title=c.title,
        version_number=c.version_number,
        document_type=c.document_type,
        section=c.section_path,
        chunk_id=c.chunk_id,
    )
