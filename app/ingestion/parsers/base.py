from abc import ABC, abstractmethod

from app.ingestion.parsers.models import ParsedDocument


class DocumentParser(ABC):
    # Identify the parser implementation. Bump ``version`` whenever output
    # changes for the same input: stored parse checkpoints are reused only
    # when name and version both match (see app/ingestion/worker.py).
    name: str
    version: str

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
