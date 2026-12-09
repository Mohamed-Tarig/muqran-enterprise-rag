from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import BaseModel


class SourceDocument(BaseModel):
    external_id: str
    title: str
    source_uri: str
    department: str
    language: str
    access_group: str
    # Content type (policy, faq, handbook...); drives source authority.
    document_type: str | None = None
    mime_type: str
    source_updated_at: datetime
    effective_from: datetime | None = None


class SourceConnector(ABC):
    @abstractmethod
    def list_documents(self) -> list[SourceDocument]:
        raise NotImplementedError

    @abstractmethod
    def fetch_document(self, document: SourceDocument) -> bytes:
        raise NotImplementedError
