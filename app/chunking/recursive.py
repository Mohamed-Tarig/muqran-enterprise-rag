from app.chunking.models import Chunk, ChunkerConfig
from app.chunking.text_splitter import split_text
from app.ingestion.parsers.models import ParsedDocument


class RecursiveChunker:
    """Baseline: flattens the document and splits it by size only.

    Ignores headings and tables on purpose; it is the control group for the
    structure-aware chunker.
    """

    name = "recursive"
    version = "1.0"

    def __init__(self, config: ChunkerConfig | None = None):
        self.config = config or ChunkerConfig()

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        text = "\n\n".join(
            block.text.strip() for block in document.blocks if block.text.strip()
        )
        pieces = split_text(
            text,
            max_chars=self.config.max_chars,
            overlap_chars=self.config.overlap_chars,
        )
        return [Chunk(chunk_index=i, text=piece) for i, piece in enumerate(pieces)]
