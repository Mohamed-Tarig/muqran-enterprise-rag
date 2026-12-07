from abc import ABC, abstractmethod

from app.ingestion.parsers.models import ParsedDocument


class DocumentParser(ABC):
    @abstractmethod
    def supports(self, mime_type: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        raise NotImplementedError
