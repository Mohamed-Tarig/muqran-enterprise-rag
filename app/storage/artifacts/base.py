from abc import ABC, abstractmethod


class ArtifactStore(ABC):
    @abstractmethod
    def put(self, content: bytes) -> str:
        raise NotImplementedError

    @abstractmethod
    def get(self, artifact_uri: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def exists(self, artifact_uri: str) -> bool:
        raise NotImplementedError
