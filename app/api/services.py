"""Everything the API needs, built once at startup and injectable in tests."""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from app.generation import AnswerService
from app.security.identity import DirectoryResolver
from app.security.limits import GenerationGate, RateLimiter
from app.security.tokens import TokenVerifier


@dataclass
class ApiServices:
    engine: Engine
    verifier: TokenVerifier
    directory: DirectoryResolver
    answers: AnswerService
    rate_limiter: RateLimiter
    gate: GenerationGate
    index_generation: str | None = None
    # Serving-index readiness (schema and coverage); None in tests.
    index_check: Callable | None = None


def build_services() -> ApiServices:
    from app.core.config import settings
    from app.generation import OllamaChat
    from app.indexing.factory import build_indexer
    from app.indexing.serving_check import CachedIndexCheck
    from app.retrieval.factory import build_retriever
    from app.storage.postgres import engine

    indexer = build_indexer(settings)
    llm = OllamaChat(settings.generation_model, base_url=settings.ollama_url)
    retriever = build_retriever(settings, indexer, engine)
    return ApiServices(
        engine=engine,
        verifier=TokenVerifier.from_file(
            settings.auth_public_key_path,
            issuer=settings.auth_issuer,
            audience=settings.auth_audience,
            leeway_seconds=settings.auth_clock_skew_seconds,
            required_scope=settings.auth_required_scope,
        ),
        directory=DirectoryResolver(engine),
        answers=AnswerService(retriever, llm),
        rate_limiter=RateLimiter(settings.rate_limit_per_minute),
        gate=GenerationGate(
            settings.max_concurrent_generations,
            settings.generation_queue_timeout_seconds,
            settings.generation_max_waiting,
        ),
        index_generation=indexer.generation.name,
        index_check=CachedIndexCheck(engine, indexer.vector_index),
    )
