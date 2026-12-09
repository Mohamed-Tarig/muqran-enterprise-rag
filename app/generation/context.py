"""Turn retrieved chunks into numbered passages for the prompt."""

import json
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

    @property
    def section(self) -> str:
        c = self.chunk
        return " > ".join(p for p in c.section_path if p != c.title)

    @property
    def effective(self) -> str:
        return (self.chunk.effective_from or "")[:10] or "n/a"

    def to_prompt(self) -> dict:
        """The passage as a JSON object. Serialized with ``json.dumps``, its
        text cannot forge a passage boundary or a header: quotes and newlines
        inside a document are escaped."""
        c = self.chunk
        return {
            "id": self.number,
            "title": c.title,
            "document": c.external_id,
            "version": c.version_number,
            "type": c.document_type or "unknown",
            "authority": authority(c.document_type),
            "effective": self.effective,
            "section": self.section,
            "text": c.text,
        }

    def render(self) -> str:
        """Human-readable form, for logs and debugging."""
        c = self.chunk
        header = (
            f"[{self.number}] {c.title} | {c.external_id} v{c.version_number} | "
            f"type: {c.document_type or 'unknown'} ({authority(c.document_type)}) | "
            f"effective: {self.effective}"
        )
        lines = [header]
        if self.section:
            lines.append(f"Section: {self.section}")
        lines.append(c.text)
        return "\n".join(lines)

    def grounding_text(self) -> str:
        """Text a number in the answer may legitimately come from: the body,
        title, section, document ID and effective date. Not the version label,
        so "v2" in the header cannot vouch for a fabricated "2 days"."""
        c = self.chunk
        parts = (c.title, c.external_id, self.section, self.effective, c.text)
        return "\n".join(parts)


def assemble(chunks: list[RetrievedChunk], max_chars: int) -> list[Passage]:
    """Keep chunks in rank order until the character budget is used, counting
    each passage as it will be sent (metadata included).

    The first chunk is always kept: chunks are bounded by the chunker (about
    1,000 characters), so it always fits, and the best evidence is never
    dropped for size. The model call itself rejects a prompt that does not
    fit the context window (``GenerationError``).
    """
    passages: list[Passage] = []
    used = 0
    for chunk in _authority_first(chunks):
        passage = Passage(number=len(passages) + 1, chunk=chunk)
        size = len(json.dumps(passage.to_prompt(), ensure_ascii=False))
        if passages and used + size > max_chars:
            break
        passages.append(passage)
        used += size
    return passages


_RANK = {"official": 0, "guidance": 1, "summary (may be outdated)": 2, "unknown": 3}


def _authority_first(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Official sources first, retrieval order kept within each level."""
    return sorted(chunks, key=lambda c: _RANK[authority(c.document_type)])
