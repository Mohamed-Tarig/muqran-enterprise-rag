import json
import mimetypes
from pathlib import Path

from app.ingestion.connectors.base import (
    SourceConnector,
    SourceDocument,
)


class FilesystemConnector(SourceConnector):
    def __init__(self, root_path: str | Path):
        self.root_path = Path(root_path).expanduser().resolve()

    def _resolve_path(self, path: str) -> Path:
        resolved = (self.root_path / path).resolve()

        if not resolved.is_relative_to(self.root_path):
            raise ValueError("Path outside knowledge source")

        return resolved

    def list_documents(self) -> list[SourceDocument]:
        manifest_path = self._resolve_path("manifest.json")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        documents = []

        for item in manifest["documents"]:
            file_path = self._resolve_path(item["path"])

            mime_type, _ = mimetypes.guess_type(file_path.name)

            document = SourceDocument(
                **{key: value for key, value in item.items() if key != "path"},
                source_uri=file_path.as_uri(),
                mime_type=mime_type or "application/octet-stream",
            )

            documents.append(document)

        return documents

    def fetch_document(self, document: SourceDocument) -> bytes:
        from urllib.parse import unquote, urlparse

        uri = urlparse(document.source_uri)

        if uri.scheme != "file" or uri.netloc:
            raise ValueError("Invalid local file URI")

        file_path = self._resolve_path(unquote(uri.path))

        return file_path.read_bytes()
