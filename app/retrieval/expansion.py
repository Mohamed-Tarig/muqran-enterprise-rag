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
    def __init__(self, llm: ChatModel, max_chars: int = 400):
        self.llm = llm
        self.max_chars = max_chars
        self._cache: dict[str, str] = {}  # successes only; failures retry

    def translate(self, query: str) -> str | None:
        if query not in self._cache:
            translated = self._translate(query)
            if translated is None:
                return None
            if len(self._cache) >= 1024:
                self._cache.pop(next(iter(self._cache)))
            self._cache[query] = translated
        return self._cache[query]

    def expand(self, query: str) -> list[str]:
        """The original query, plus its translation when one is available.
        A failed translation degrades to the original query alone."""
        translated = self.translate(query.strip())
        return [query, translated] if translated else [query]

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
