from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "EverRecall POC"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api"

    # Single-User POC Workspace
    poc_user_id: str = "poc-user"
    poc_user_email: str = "poc@everrecall.local"
    poc_user_name: str = "EverRecall POC User"

    # Optional legacy JWT settings (kept non-breaking for core security helpers)
    jwt_secret_key: str = Field(
        default="local-poc-unused-jwt-secret-key-0123456789",
        min_length=16,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database (SQLite default for portable local POC; set DATABASE_URL for MySQL)
    sqlite_path: str = str(Path(__file__).resolve().parents[2] / "everrecall.db")
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "everrecall_user"
    mysql_password: str = "everrecall_pass"
    mysql_database: str = "everrecall"
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

    # ChromaDB & Embeddings
    chroma_persist_directory: str = str(Path(__file__).resolve().parents[2] / "chroma_data")
    chroma_collection_name: str = "everrecall_memories"
    embedding_model_name: str = "all-MiniLM-L6-v2"
    embedding_batch_size: int = 32

    # Multi-LLM Shared Defaults
    default_llm_provider: str = "groq"
    llm_temperature: float = Field(default=0.2, alias="GROQ_TEMPERATURE")
    llm_max_tokens: int = Field(default=1024, alias="GROQ_MAX_TOKENS")
    llm_timeout_seconds: int = Field(default=30, alias="GROQ_TIMEOUT_SECONDS")

    # Groq
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    groq_models: str = "openai/gpt-oss-20b,openai/gpt-oss-120b,qwen/qwen3.8-27b"

    # Google Gemini (accepts GEMINI_API_KEY or GOOGLE_API_KEY)
    gemini_api_key: str = ""
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_models: str = "gemini-3.5-flash-lite,gemini-3.8-flash"

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_models: str = "gpt-4o-mini,gpt-4.1-mini"

    # Retrieval & Conflict defaults
    default_top_k: int = 5
    default_similarity_threshold: float = 0.24
    default_max_context_tokens: int = 1500
    conflict_similarity_threshold: float = 0.55

    # Memory Extraction rules
    extraction_min_message_length: int = 5
    extraction_min_importance: float = 0.35

    # Rate Limiting
    rate_limit_requests_per_minute: int = 240

    @computed_field
    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override
        backend_root = Path(__file__).resolve().parents[2]
        raw_path = Path(self.sqlite_path)
        db_file = raw_path if raw_path.is_absolute() else (backend_root / raw_path).resolve()
        return f"sqlite:///{db_file.as_posix()}"

    @computed_field
    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @computed_field
    @property
    def effective_gemini_api_key(self) -> str:
        return (self.gemini_api_key or self.google_api_key).strip()

    @computed_field
    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.strip())

    @computed_field
    @property
    def gemini_configured(self) -> bool:
        return bool(self.effective_gemini_api_key)

    @computed_field
    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())

    def model_list_for(self, provider: str) -> List[str]:
        raw = {
            "groq": self.groq_models,
            "gemini": self.gemini_models,
            "openai": self.openai_models,
        }.get(provider, "")
        items = [m.strip() for m in raw.split(",") if m.strip()]
        return items


@lru_cache
def get_settings() -> Settings:
    return Settings()
