from dataclasses import dataclass
from typing import Protocol


class EmbeddingError(Exception):
    """The embedding backend failed; usually transient (server down, timeout)."""


@dataclass(frozen=True)
class ModelProfile:
    """How a model expects queries and documents to be formatted.

    Several retrieval embedders are trained with asymmetric prompts; using
    the wrong one silently lowers quality.
    """

    query_template: str = "{text}"
    document_template: str = "{text}"


class Embedder(Protocol):
    model: str

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


MODEL_PROFILES: dict[str, ModelProfile] = {
    "bge-m3": ModelProfile(),
    "qwen3-embedding:0.6b": ModelProfile(
        query_template=(
            "Instruct: Given an employee question, retrieve company document "
            "passages that answer it\nQuery: {text}"
        ),
    ),
    "embeddinggemma": ModelProfile(
        query_template="task: search result | query: {text}",
        document_template="title: none | text: {text}",
    ),
}


def model_slug(model: str) -> str:
    """Model name usable in collection names and generation identifiers."""
    return model.replace(":", "-").replace("/", "-")
