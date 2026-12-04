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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
