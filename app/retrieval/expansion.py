"""Bilingual query expansion.

Muqran's documents are in Arabic or English, and employees ask in either.
Dense embeddings are multilingual and partly bridge the gap; BM25 cannot: an
English question shares no terms with an Arabic policy. Translating the
question into the other language and searching with both versions lets each
search match documents written in either language.

The translation only shapes the search. Access control is unchanged (every
search is filtered by the user's groups), and the original question is what
the answer model and the reranker see.
"""

import logging
import threading

from app.generation.llm import ChatModel, GenerationError
from app.generation.validation import detect_language

logger = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {"translation": {"type": "string"}},
    "required": ["translation"],
}
TARGET = {"ar": "English", "en": "Arabic (Modern Standard)"}
PROMPT = (
    "Translate the employee's question into {target} so it can be used as a "
    "search query. Keep document IDs, grade codes, numbers and amounts "
    "exactly as written. Translate only; do not answer or add anything. "
    'Return JSON: {{"translation": "..."}}'
)


class QueryTranslator:
    """``cache_size`` is 0 in the API: a cache shared across users would let
    one employee infer, from a faster response, that someone else recently
    asked the same question. Evaluations enable it to avoid repeat calls."""

    def __init__(self, llm: ChatModel, max_chars: int = 400, cache_size: int = 0):
        self.llm = llm
        self.max_chars = max_chars
        self.cache_size = cache_size
        self._cache: dict[str, str] = {}  # successes only; failures retry
        self._lock = threading.Lock()

    def expand(self, query: str) -> list[str]:
        """The original query, plus its translation when one is available.
        A failed translation degrades to the original query alone."""
        translated = self.translate(query.strip())
        return [query, translated] if translated else [query]

    def translate(self, query: str) -> str | None:
        if self.cache_size:
            with self._lock:
                cached = self._cache.get(query)
            if cached is not None:
                return cached
        translated = self._translate(query)
        if translated is not None and self.cache_size:
            with self._lock:
                if len(self._cache) >= self.cache_size:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[query] = translated
        return translated

    def _translate(self, query: str) -> str | None:
        target = TARGET[detect_language(query)]
        try:
            completion = self.llm.complete_json(
                [
                    {"role": "system", "content": PROMPT.format(target=target)},
                    {"role": "user", "content": query},
                ],
                SCHEMA,
            )
        except GenerationError as exc:
            logger.warning("query translation failed: %s", type(exc).__name__)
            return None
        text = str(completion.data.get("translation") or "").strip()
        if not text or text == query:
            return None
        return text[: self.max_chars]


def build_translator(model: str, base_url: str, timeout_seconds: float, cache_size=0):
    """A translation client separate from the answer client: a short
    deadline and a small output cap, so a stalled translation falls back to
    the original query within seconds instead of holding a GPU slot for the
    answer client's two minutes."""
    from app.generation.llm import OllamaChat

    llm = OllamaChat(
        model,
        base_url=base_url,
        # Same context size as the answer client: Ollama reloads the model
        # when num_ctx changes, which cost about 3 s per call when they
        # differed.
        num_ctx=4096,
        max_output_tokens=96,
        timeout_seconds=timeout_seconds,
    )
    return QueryTranslator(llm, cache_size=cache_size)
