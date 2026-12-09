import httpx

from app.embeddings.base import MODEL_PROFILES, EmbeddingError, ModelProfile


class OllamaEmbedder:
    """Embeddings served by an Ollama instance (``/api/embed``).

    The model runs in a separate process, like a hosted embedding API or a
    TEI server would in production, so the application stays lightweight.
    """

    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        batch_size: int = 32,
        timeout_seconds: float = 120.0,
        profile: ModelProfile | None = None,
    ):
        self.model = model
        self.batch_size = batch_size
        self.profile = profile or MODEL_PROFILES.get(model, ModelProfile())
        self._client = httpx.Client(base_url=base_url, timeout=timeout_seconds)
        self._dimension: int | None = None

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self._dimension = len(self._embed(["dimension probe"])[0])
        return self._dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        formatted = [self.profile.document_template.format(text=t) for t in texts]
        vectors: list[list[float]] = []
        for start in range(0, len(formatted), self.batch_size):
            vectors.extend(self._embed(formatted[start : start + self.batch_size]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self.profile.query_template.format(text=text)])[0]

    def _embed(self, inputs: list[str]) -> list[list[float]]:
        if not inputs:
            return []
        try:
            # truncate=False: an over-long chunk must fail loudly instead of
            # being embedded without its tail.
            response = self._client.post(
                "/api/embed",
                json={"model": self.model, "input": inputs, "truncate": False},
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama embedding failed: {exc}") from exc

        if response.status_code == 400:
            # The input itself is rejected (e.g. longer than the context);
            # retrying the same chunk cannot succeed.
            raise ValueError(f"Embedding input rejected: {response.text[:200]}")
        if response.is_error:
            raise EmbeddingError(
                f"Ollama embedding failed: HTTP {response.status_code}"
            )

        embeddings = response.json().get("embeddings")
        if not embeddings or len(embeddings) != len(inputs):
            raise EmbeddingError("Ollama returned an unexpected number of vectors")

        if self._dimension is None:
            self._dimension = len(embeddings[0])
        return embeddings

    def close(self) -> None:
        self._client.close()
