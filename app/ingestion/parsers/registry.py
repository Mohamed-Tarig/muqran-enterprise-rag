from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.models import ParsedDocument


class UnsupportedDocumentTypeError(ValueError):
    pass


class ParserRegistry:
    def __init__(self, parsers: list[DocumentParser]):
        self.parsers = list(parsers)

    def get_parser(self, mime_type: str) -> DocumentParser:
        normalized_type = mime_type.split(";", 1)[0].strip().lower()

        for parser in self.parsers:
            if parser.supports(normalized_type):
                return parser

        raise UnsupportedDocumentTypeError(f"No parser registered for {mime_type}")

    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        normalized_type = mime_type.split(";", 1)[0].strip().lower()

        parser = self.get_parser(normalized_type)

        return parser.parse(
            content=content,
            mime_type=normalized_type,
            language=language,
        )
