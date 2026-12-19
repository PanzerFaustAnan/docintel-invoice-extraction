"""All settings come from environment variables (.env), never from code."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://docintel:docintel@localhost:5432/docintel"
    storage_dir: str = "/data/storage"
    max_upload_mb: int = 50

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"

    embedding_model: str = "BAAI/bge-small-en-v1.5"   # small, runs on CPU, 384 numbers per text
    embeddings_enabled: bool = True

    max_attempts: int = 3          # a failed document can be reprocessed up to this many times
    stale_after_minutes: int = 30  # a "processing" job older than this is assumed crashed

    api_key: str = ""  # empty = no API key required (local development)
    cors_origins: str = "http://localhost:5173"


settings = Settings()
