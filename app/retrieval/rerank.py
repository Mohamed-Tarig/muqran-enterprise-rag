"""Cross-encoder reranking.

A bi-encoder (the embedding model) encodes question and chunk separately and
compares vectors; a cross-encoder reads them together and scores relevance
directly. It is far more accurate and far too slow to run over a corpus, so
it reorders a short candidate list.

Default model: ``BAAI/bge-reranker-v2-m3`` (multilingual including Arabic,
Apache-2.0). Runs locally; no document text leaves the machine. Requires the
optional ``rerank`` dependencies (``uv sync --extra rerank``).
"""

from typing import Protocol


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model: str, device: str | None = None, max_length: int = 512):
        import torch
        from sentence_transformers import CrossEncoder

        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model_name = model
        self.model = CrossEncoder(
            model,
            device=device,
            max_length=max_length,
            model_kwargs={"torch_dtype": torch.float16} if device == "cuda" else {},
        )

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        scores = self.model.predict(
            [(query, t) for t in texts], batch_size=16, show_progress_bar=False
        )
        return [float(s) for s in scores]
