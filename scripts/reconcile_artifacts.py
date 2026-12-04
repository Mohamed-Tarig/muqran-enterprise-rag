from pathlib import Path
from urllib.parse import unquote, urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ingestion.hashing import compute_content_hash
from app.storage.artifacts.local import LocalArtifactStore
from app.storage.models import Document, DocumentVersion
from app.storage.postgres import engine


def main():
    store = LocalArtifactStore(settings.artifact_root)

    stats = {
        "reconciled": 0,
        "already_linked": 0,
        "unrecoverable": 0,
    }

    with Session(engine) as session, session.begin():
        rows = session.execute(
            select(DocumentVersion, Document).join(
                Document,
                DocumentVersion.document_id == Document.id,
            )
        ).all()

        for version, document in rows:
            if version.artifact_uri:
                content = store.get(version.artifact_uri)

                if compute_content_hash(content) != version.content_hash:
                    raise ValueError("Version hash mismatch")

                stats["already_linked"] += 1
                continue

            uri = urlparse(document.source_uri)

            if uri.scheme != "file" or uri.netloc:
                stats["unrecoverable"] += 1
                continue

            original = Path(unquote(uri.path))

            candidates = [
                original,
                Path(str(original) + ".bak"),
            ]

            recovered = False

            for candidate in candidates:
                if not candidate.is_file():
                    continue

                content = candidate.read_bytes()

                if compute_content_hash(content) != version.content_hash:
                    continue

                version.artifact_uri = store.put(content)

                stats["reconciled"] += 1
                recovered = True

                print(f"Recovered: {document.external_id} v{version.version_number}")

                break

            if not recovered:
                stats["unrecoverable"] += 1

                print(
                    f"Unrecoverable: {document.external_id} v{version.version_number}"
                )

    print(f"\nReconciliation: {stats}")


if __name__ == "__main__":
    main()
