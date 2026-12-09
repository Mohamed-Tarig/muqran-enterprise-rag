from dataclasses import dataclass, field
from typing import Protocol

from app.ingestion.parsers.models import ParsedDocument


@dataclass(frozen=True)
class Chunk:
    """A retrievable unit of a document version.

    ``text`` is the content shown to the LLM and used for evidence matching.
    ``section_path`` is the heading trail; indexers may prepend it (and the
    document title) to the text that gets embedded.
    """

    chunk_index: int
    text: str
    section_path: tuple[str, ...] = ()
    block_types: tuple[str, ...] = ()
    page_start: int | None = None
    page_end: int | None = None

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass(frozen=True)
class ChunkerConfig:
    max_chars: int = 1000
    min_chars: int = 200
    overlap_chars: int = 150


class Chunker(Protocol):
    name: str
    version: str
    config: ChunkerConfig

    def chunk(self, document: ParsedDocument) -> list[Chunk]: ...


@dataclass
class _Piece:
    """Intermediate unit: one paragraph, list run, or table slice."""

    text: str
    block_type: str
    section_path: tuple[str, ...]
    pages: list[int] = field(default_factory=list)
