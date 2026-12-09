import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx


class GenerationError(Exception):
    """The LLM backend failed (unreachable, timeout, server error, malformed
    output, or a prompt that does not fit the context window)."""


@dataclass(frozen=True)
class Completion:
    data: dict
    model: str
    prompt_tokens: int
    output_tokens: int
    latency_ms: float


class ChatModel(Protocol):
    model: str

    def complete_json(self, messages: list[dict], schema: dict) -> Completion: ...


class OllamaChat:
    """Chat completion constrained to a JSON schema (Ollama ``format``).

    Structured output removes a whole class of parsing failures: the model
    cannot return free text where a status and citation list are expected.
    """

    def __init__(
        self,
        model: str,
        base_url: str = "http://127.0.0.1:11434",
        think: bool = False,
        temperature: float = 0.0,
        num_ctx: int = 4096,
        max_output_tokens: int = 512,
        timeout_seconds: float = 120.0,
    ):
        self.model = model
        self.think = think
        # Thinking tokens share the window, so a thinking model gets more room.
        self.num_ctx = num_ctx if not think else num_ctx * 2
        self.answer_reserve = max_output_tokens
        # num_predict bounds a degenerate generation (small models in JSON
        # mode can loop on whitespace until the context fills up).
        self.options = {
            "temperature": temperature,
            "num_ctx": self.num_ctx,
            "num_predict": max_output_tokens if not think else max_output_tokens * 8,
        }
        self._client = httpx.Client(base_url=base_url, timeout=timeout_seconds)

    def complete_json(self, messages: list[dict], schema: dict) -> Completion:
        started = time.perf_counter()
        try:
            response = self._client.post(
                "/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "format": schema,
                    "think": self.think,
                    "stream": False,
                    "options": self.options,
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise GenerationError(f"Ollama chat failed: {exc}") from exc

        try:
            body = response.json()
            data = json.loads(body["message"]["content"])
        except (ValueError, KeyError, TypeError) as exc:
            raise GenerationError("Model returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise GenerationError("Model output is not a JSON object")

        prompt_tokens = body.get("prompt_eval_count", 0)
        # Ollama silently drops the start of a prompt longer than num_ctx; the
        # model would then answer without the system rules or the first
        # passages, while citations still look valid.
        if prompt_tokens + self.answer_reserve > self.num_ctx:
            raise GenerationError(
                f"Prompt of {prompt_tokens} tokens does not fit num_ctx {self.num_ctx}"
            )

        return Completion(
            data=data,
            model=self.model,
            prompt_tokens=prompt_tokens,
            output_tokens=body.get("eval_count", 0),
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    def close(self) -> None:
        self._client.close()
