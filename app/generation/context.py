"""Turn retrieved chunks into numbered passages for the prompt."""

from dataclasses import dataclass

from app.retrieval.models import RetrievedChunk

# Content types grouped by authority. Official documents decide; guidance
# explains; summaries (handbook, FAQ) are convenient but may be outdated.
OFFICIAL = {"policy", "authority_matrix", "procedure", "runbook", "plan", "form"}
GUIDANCE = {"guide", "knowledge_article"}
SUMMARY = {"handbook", "faq"}


def authority(document_type: str | None) -> str:
    if document_type in OFFICIAL:
        return "official"
    if document_type in GUIDANCE:
        return "guidance"
    if document_type in SUMMARY:
        return "summary (may be outdated)"
    return "unknown"


@dataclass(frozen=True)
class Passage:
    number: int
    chunk: RetrievedChunk

    def render(self) -> str:
        c = self.chunk
        effective = (c.effective_from or "")[:10] or "n/a"
        section = " > ".join(p for p in c.section_path if p != c.title)
        header = (
            f"[{self.number}] {c.title} | {c.external_id} v{c.version_number} | "
            f"type: {c.document_type or 'unknown'} ({authority(c.document_type)}) | "
            f"effective: {effective}"
        )
        lines = [header]
        if section:
            lines.append(f"Section: {section}")
        lines.append(c.text)
        return "\n".join(lines)


def assemble(chunks: list[RetrievedChunk], max_chars: int) -> list[Passage]:
    """Keep chunks in rank order until the character budget is used.

    The first chunk is always kept, even if it alone exceeds the budget, so
    the best evidence is never dropped for size.
    """
    passages: list[Passage] = []
    used = 0
    for chunk in chunks:
        rendered = len(chunk.text) + 120  # header overhead
        if passages and used + rendered > max_chars:
            break
        passages.append(Passage(number=len(passages) + 1, chunk=chunk))
        used += rendered
    return passages
