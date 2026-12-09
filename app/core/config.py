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
    contextual_header: bool = True

    # Answer generation (Ollama). The judge is only used by evaluation.
    generation_model: str = "qwen3:8b"
    judge_model: str = "qwen3:8b"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
