import os
import re
import tempfile
from pathlib import Path

from app.ingestion.hashing import compute_content_hash
from app.storage.artifacts.base import ArtifactStore


class LocalArtifactStore(ArtifactStore):
    URI_PREFIX = "artifact://sha256/"

    def __init__(self, root_path: str | Path):
        self.root_path = Path(root_path).expanduser().resolve()
        self.root_path.mkdir(parents=True, exist_ok=True)

    def _get_path(self, artifact_uri: str) -> Path:
        if not artifact_uri.startswith(self.URI_PREFIX):
            raise ValueError("Invalid artifact URI")

        content_hash = artifact_uri[len(self.URI_PREFIX) :]

        if not re.fullmatch(r"[a-f0-9]{64}", content_hash):
            raise ValueError("Invalid artifact hash")

        return self.root_path / content_hash[:2] / content_hash

    def put(self, content: bytes) -> str:
        content_hash = compute_content_hash(content)
        artifact_uri = f"{self.URI_PREFIX}{content_hash}"

        path = self._get_path(artifact_uri)
        path.parent.mkdir(parents=True, exist_ok=True)

        if self._is_intact(artifact_uri):
            return artifact_uri

        temp_path = None

        try:
            with tempfile.NamedTemporaryFile(
                dir=path.parent,
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)

                temp_file.write(content)
                temp_file.flush()
                os.fsync(temp_file.fileno())

            try:
                # Publish without overwriting: fails if another writer won.
                os.link(temp_path, path)
            except FileExistsError:
                if not self._is_intact(artifact_uri):
                    # A corrupted file occupies the path. We hold bytes that
                    # hash to this name, so replacing it atomically is a repair.
                    os.replace(temp_path, path)
                    temp_path = None

        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        return artifact_uri

    def _is_intact(self, artifact_uri: str) -> bool:
        try:
            self.get(artifact_uri)
        except FileNotFoundError:
            return False
        except ValueError:
            # Bytes on disk no longer match their content hash.
            return False

        return True

    def get(self, artifact_uri: str) -> bytes:
        path = self._get_path(artifact_uri)
        content = path.read_bytes()

        expected_hash = artifact_uri[len(self.URI_PREFIX) :]
        actual_hash = compute_content_hash(content)

        if actual_hash != expected_hash:
            raise ValueError("Artifact integrity check failed")

        return content

    def exists(self, artifact_uri: str) -> bool:
        return self._get_path(artifact_uri).is_file()
