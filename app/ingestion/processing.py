from app.ingestion.normalization import normalize_document
from app.ingestion.parsers.docx import DOCXParser
from app.ingestion.parsers.markdown import MarkdownParser
from app.ingestion.parsers.models import ParsedDocument
from app.ingestion.parsers.pdf import PDFParser
from app.ingestion.parsers.registry import ParserRegistry


def create_parser_registry() -> ParserRegistry:
    return ParserRegistry(
        [
            MarkdownParser(),
            PDFParser(),
            DOCXParser(),
        ]
    )


class DocumentProcessor:
    def __init__(self, registry: ParserRegistry):
        self.registry = registry

    def process(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        if not content:
            raise ValueError("Document content is empty")

        parsed = self.registry.parse(
            content=content,
            mime_type=mime_type,
            language=language,
        )

        normalized = normalize_document(parsed)

        if not any(block.text.strip() for block in normalized.blocks):
            raise ValueError("Parsed document contains no content")

        return normalized
