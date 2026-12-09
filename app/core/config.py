from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Muqran Knowledge Hub"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str
    postgres_user: str
    postgres_password: str
    artifact_root: str = "data/artifacts"
    ingestion_job_timeout_seconds: int = 300

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection_prefix: str = "muqran"

    # Indexing generation: changing any of these creates a new collection.
    ollama_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "qwen3-embedding:0.6b"
    chunker: str = "structure"
    chunk_max_chars: int = 1000
    chunk_min_chars: int = 200
    chunk_overlap_chars: int = 150
    # Hybrid retrieval: BM25 sparse vectors in the index, fused with dense
    # results (RRF), then optionally reranked by a cross-encoder.
    # Hybrid retrieval (ADR-011): BM25 sparse vectors in the index, fused
    # with dense results by RRF; used for identifier queries (auto mode).
    index_lexical: bool = True
    # auto: hybrid for queries naming an identifier, dense otherwise.
    retrieval_mode: str = "auto"  # dense | lexical | hybrid | auto
    retrieval_translate: bool = False
    translation_timeout_seconds: float = 5.0
    retrieval_candidates: int = 30  # per search, before fusion
    # Off by default: measured to demote conflicting and current sources.
    rerank_model: str | None = None  # e.g. "BAAI/bge-reranker-v2-m3"
    rerank_candidates: int = 20
    contextual_header: bool = True

    # Answer generation (Ollama). The judge is only used by evaluation.
    generation_model: str = "qwen3:8b"
    judge_model: str = "qwen3:8b"

    # Authentication. Tokens are RS256 JWTs from the identity provider; in
    # production the issuer is Microsoft Entra ID and the key comes from its
    # JWKS endpoint. Locally, scripts/issue_token.py plays the provider.
    auth_issuer: str = "https://login.muqran.example/dev"
    auth_audience: str = "api://muqran-knowledge-hub"
    auth_public_key_path: str = "secrets/jwt_public.pem"
    auth_private_key_path: str = "secrets/jwt_private.pem"  # dev issuer only
    auth_clock_skew_seconds: int = 60
    # Delegated permission the caller must hold (Entra "scp" claim).
    auth_required_scope: str = "Knowledge.Ask"

    # Abuse and capacity protection for the query API.
    rate_limit_per_minute: int = 10
    max_concurrent_generations: int = 2
    generation_queue_timeout_seconds: float = 20.0
    generation_max_waiting: int = 8
    max_request_bytes: int = 16_384

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
