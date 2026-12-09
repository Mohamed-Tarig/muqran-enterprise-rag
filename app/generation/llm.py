import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx


class GenerationError(Exception):
    """The LLM backend failed (unreachable, timeout, server error)."""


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
        num_ctx: int = 8192,
        max_output_tokens: int = 512,
        timeout_seconds: float = 120.0,
    ):
        self.model = model
        self.think = think
        # num_predict bounds a degenerate generation (small models in JSON
        # mode can loop on whitespace until the context fills up).
        self.options = {
            "temperature": temperature,
            "num_ctx": num_ctx,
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

        body = response.json()
        try:
            data = json.loads(body["message"]["content"])
        except (KeyError, json.JSONDecodeError) as exc:
            raise GenerationError("Model returned invalid JSON") from exc

        return Completion(
            data=data,
            model=self.model,
            prompt_tokens=body.get("prompt_eval_count", 0),
            output_tokens=body.get("eval_count", 0),
            latency_ms=(time.perf_counter() - started) * 1000,
        )

    def close(self) -> None:
        self._client.close()
