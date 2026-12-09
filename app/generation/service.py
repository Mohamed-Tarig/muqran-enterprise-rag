import time
from dataclasses import dataclass, field

from app.generation.context import Passage, assemble, authority
from app.generation.llm import ChatModel, GenerationError
from app.generation.prompts import ANSWER_SCHEMA, build_messages
from app.generation.validation import (
    detect_language,
    ungrounded_numbers,
    untrusted_links,
)

ANSWERED = "answered"
CONFLICT = "conflict"
INSUFFICIENT = "insufficient_evidence"

# Longer questions are rejected rather than truncated: the prompt must fit
# the model's context window with its rules and passages intact.
MAX_QUESTION_CHARS = 1000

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
    # The model backend failed: no answer, but not because the documents lack
    # one. Callers report an outage, not an abstention.
    backend_failed: bool = False

    @property
    def total_ms(self) -> float:
        return self.retrieval_ms + self.generation_ms


class AnswerService:
    """Retrieve, assemble context, generate, then validate.

    Guarantees enforced in code, not left to the model:
    - no retrieved evidence -> abstain without calling the LLM;
    - citations must point at passages actually shown to the model;
    - an answer with no valid citation is not shown (abstain instead);
    - an answer with a number absent from its cited passages is not shown;
    - an abstention always uses the fixed message (no uncited model text);
    - an answer linking outside the company's domains is not shown;
    - a conflict must cite two different official documents;
    - access to every cited passage is re-checked before release.

    ``retriever`` must provide ``retrieve(question, user_groups, top_k)`` and
    ``authorize(chunks, user_groups)`` (see ``DenseRetriever``).
    """

    def __init__(
        self,
        retriever,
        llm: ChatModel,
        top_k: int = 6,
        context_chars: int = 6000,
        trusted_domains: tuple[str, ...] = ("muqran.example",),
    ):
        self.trusted_domains = trusted_domains
        self.retriever = retriever
        self.llm = llm
        self.top_k = top_k
        self.context_chars = context_chars

    def answer(self, question: str, user_groups: list[str]) -> Answer:
        question = question.strip()
        language = detect_language(question)
        if not question or len(question) > MAX_QUESTION_CHARS:
            return Answer(
                question=question[:MAX_QUESTION_CHARS],
                language=language,
                status=INSUFFICIENT,
                text=NOT_FOUND[language],
                citations=[],
                passages=[],
                warnings=["question_rejected_length"],
            )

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
                backend_failed=True,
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
        cited = completion.data.get("citations")
        self._validate(result, cited if isinstance(cited, list) else [])
        self.recheck_access(result, user_groups)
        return result

    def recheck_access(self, result: Answer, user_groups: list[str]) -> None:
        """Access can be revoked while the model is generating. The model saw
        every passage, cited or not, so every one must still be readable with
        the user's current groups; otherwise nothing derived from them is
        released. Called again by the API with groups re-read from the
        directory just before release."""
        if result.status == INSUFFICIENT or not result.passages:
            return  # the fixed not-found text carries nothing from a passage
        chunks = [p.chunk for p in result.passages]
        allowed = {c.chunk_id for c in self.retriever.authorize(chunks, user_groups)}
        if any(c.chunk_id not in allowed for c in chunks):
            _abstain(result, "access_revoked_during_generation")

    def _validate(self, result: Answer, cited: list) -> None:
        by_number = {p.number: p for p in result.passages}
        valid = list(dict.fromkeys(n for n in cited if n in by_number))
        if len(valid) != len(cited):
            result.warnings.append("invalid_citation_dropped")

        if result.status not in (ANSWERED, CONFLICT, INSUFFICIENT):
            result.warnings.append("unknown_status")
            result.status = INSUFFICIENT

        if result.status == INSUFFICIENT:
            # Never pass the model's own wording through: an abstention may
            # still contain an uncited claim.
            _abstain(result)
            return

        if not result.text:
            _abstain(result, "empty_answer")
            return

        if not valid:
            # An uncited claim cannot be verified by the employee: abstain.
            _abstain(result, "uncited_answer_suppressed")
            return

        result.citations = [_citation(by_number[n]) for n in valid]
        unsupported = ungrounded_numbers(
            result.text,
            [by_number[n].grounding_text() for n in valid],
            result.question,
        )
        if unsupported:
            # A wrong amount or deadline is the most damaging error in policy
            # answers: an unverifiable number is not shown.
            _abstain(result, "ungrounded_numbers:" + ",".join(sorted(unsupported)))
            return

        foreign = untrusted_links(result.text, self.trusted_domains)
        if foreign:
            _abstain(result, "untrusted_link:" + ",".join(sorted(foreign)))
            return

        if result.status == CONFLICT:
            official = {
                c.external_id
                for c in result.citations
                if authority(c.document_type) == "official"
            }
            if len(official) < 2:
                # By definition a conflict is between two official documents.
                # A "conflict" against a summary means the text presents an
                # outdated or planted figure as equally valid: not released.
                _abstain(result, "conflict_without_two_official_sources")
                return

        if any(c.document_type is None for c in result.citations):
            # Authority labels drive source preference; a missing type
            # usually means metadata was not synced after an upgrade.
            result.warnings.append("unlabelled_source")


def _abstain(result: Answer, warning: str | None = None) -> None:
    if warning:
        result.warnings.append(warning)
    result.status = INSUFFICIENT
    result.text = NOT_FOUND[result.language]
    result.citations = []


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
