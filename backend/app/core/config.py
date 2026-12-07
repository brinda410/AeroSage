from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEROSAGE_", env_file=".env", extra="ignore")

    # Secure by default: anything other than development/test is treated as production.
    env: str = "production"
    database_url: str = "postgresql+psycopg://aerosage:aerosage@localhost:5432/aerosage"
    storage_dir: Path = Path("storage")
    storage_backend: Literal["disk", "database"] = "disk"  # database: for hosts without a persistent disk
    embedded_worker: bool = False  # run ingestion inside the API process (single-service free hosting)
    static_dir: Path | None = None  # serve the built web app from the API (single-service hosting)

    # Security
    jwt_secret: str = Field(default="", description="required outside development")
    jwt_ttl_minutes: int = 60 * 8
    cors_origins: list[str] = ["http://localhost:5173"]
    cookie_secure: bool | None = None  # default: on outside development (browsers accept it on http://localhost)
    requests_per_minute: int = 300  # per client IP, all API routes
    login_attempts_per_minute: int = 5  # per email address
    max_upload_mb: int = 40
    max_pdf_pages: int = 1500
    asks_per_minute: int = 20
    uploads_per_minute: int = 10

    # Retrieval
    embedding_provider: str = "local"  # local | openai | hashing
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    embedding_base_url: str | None = None  # any OpenAI-compatible endpoint, e.g. Gemini
    embedding_api_key: str | None = None
    embedding_batch_size: int = 100
    embedding_inputs_per_minute: int | None = None  # throttle for free tiers, e.g. 90 on Gemini free
    # Backup embeddings: a local ONNX model that never hits a quota. Every chunk gets a backup vector in its
    # own column, so the two vector spaces are never mixed; the primary (e.g. Gemini) vectors fill in when possible.
    # "openai" = a second hosted service with an OpenAI-compatible /embeddings endpoint (e.g. Cohere), for hosts
    # with too little memory for the local model. Its vectors go in the backup column, never mixed with Gemini's.
    backup_embedding: Literal["none", "fastembed", "openai"] = "none"
    backup_embedding_model: str = "BAAI/bge-small-en-v1.5"
    backup_embedding_base_url: str | None = None  # e.g. https://api.cohere.ai/compatibility/v1
    backup_embedding_api_key: str | None = None
    backup_embedding_inputs_per_minute: int | None = None  # throttle for free tiers, e.g. 300 on a Cohere trial key
    backup_embedding_cache: Path | None = None  # where the model files live (baked into the Docker image)
    rerank_model: str | None = None  # e.g. BAAI/bge-reranker-base; requires sentence-transformers
    # "cohere" sends the top candidates to Cohere's hosted reranker (rerank_model e.g. rerank-v3.5) instead of
    # running a cross-encoder locally; a refusal falls back to the fused order.
    rerank_provider: str = "local"  # local | cohere
    rerank_api_key: str | None = None
    rerank_candidates: int = 30
    rerank_calls_per_minute: int | None = None  # e.g. 10 on a Cohere trial key; searches wait their turn
    chunk_words: int = 160
    chunk_overlap_words: int = 30
    context_char_budget: int = 14000

    # LLM
    llm_provider: str = "ollama"  # ollama | openai | anthropic
    llm_model: str | None = None
    llm_base_url: str | None = None  # any OpenAI-compatible endpoint, e.g. Gemini or Groq
    llm_api_key: str | None = None
    ollama_url: str = "http://localhost:11434"
    # Backup used automatically when the primary is rate-limited, out of quota or down (e.g. Groq's free tier)
    llm_fallback_provider: str | None = None  # openai | anthropic | ollama
    llm_fallback_model: str | None = None
    llm_fallback_base_url: str | None = None
    llm_fallback_api_key: str | None = None

    # Worker
    worker_poll_seconds: float = 2.0
    worker_max_attempts: int = 3
    # A processing job whose heartbeat is older than this is treated as interrupted (worker killed or restarted).
    worker_lease_minutes: int = 10
    # One worker per deployment: on start, jobs a previous run left in `processing` go straight back to the queue.
    worker_reclaim_on_start: bool = True

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres providers hand out postgres:// or postgresql:// URLs
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def is_dev(self) -> bool:
        return self.env in ("development", "test")

    @property
    def secure_cookies(self) -> bool:
        return (not self.is_dev) if self.cookie_secure is None else self.cookie_secure

    def validate_for_runtime(self) -> None:
        if self.is_dev:
            return
        if len(self.jwt_secret) < 32:
            raise RuntimeError("AEROSAGE_JWT_SECRET must be set to at least 32 characters outside development")
        if any(o.strip() == "*" for o in self.cors_origins):
            raise RuntimeError("AEROSAGE_CORS_ORIGINS must list explicit origins, not *")

    def weak_settings(self) -> list[str]:
        """Settings that work but should be changed before exposing the app beyond your own machine."""
        warnings = []
        if ":aerosage@" in self.database_url:
            warnings.append("database password is the default; set POSTGRES_PASSWORD to a random value")
        if not self.secure_cookies and not self.is_dev:
            warnings.append("session cookies are not marked Secure")
        return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()
