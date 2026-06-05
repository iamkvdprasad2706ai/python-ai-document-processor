"""
Application configuration using Pydantic Settings.

All configuration is loaded from environment variables (12-factor app).
Values can also be read from a .env file in development.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ────────────────────────────────────────────────────────
    app_name: str = Field(default="Python AI Document Processor", description="Application name")
    app_version: str = Field(default="1.0.0", description="Application version")
    app_env: Literal["development", "staging", "production"] = Field(
        default="development", description="Deployment environment"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", description="Logging level"
    )
    debug: bool = Field(default=False, description="Enable debug mode")

    # ── API Security ───────────────────────────────────────────────────────
    api_key: str = Field(description="API key for service authentication")
    api_key_header: str = Field(default="X-API-Key", description="Header name for API key")

    # ── CORS ───────────────────────────────────────────────────────────────
    cors_origins: list[str] = Field(
        default=["http://localhost:3000"], description="Allowed CORS origins"
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | list[str]) -> list[str]:
        """Allow comma-separated string or list."""
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    # ── Azure OpenAI ───────────────────────────────────────────────────────
    azure_openai_endpoint: AnyHttpUrl = Field(description="Azure OpenAI endpoint URL")
    azure_openai_api_key: str = Field(description="Azure OpenAI API key")
    azure_openai_api_version: str = Field(
        default="2024-02-01", description="Azure OpenAI API version"
    )
    azure_openai_deployment_name: str = Field(
        default="gpt-4o", description="Azure OpenAI deployment/model name"
    )
    azure_openai_max_tokens: int = Field(
        default=4096, ge=256, le=16384, description="Maximum tokens in AI response"
    )
    azure_openai_temperature: float = Field(
        default=0.3, ge=0.0, le=2.0, description="LLM temperature (0=deterministic)"
    )

    # ── Document Processing ────────────────────────────────────────────────
    max_file_size_mb: int = Field(
        default=50, ge=1, le=200, description="Max upload file size in MB"
    )
    max_document_tokens: int = Field(
        default=100_000, description="Max document tokens before map-reduce chunking"
    )
    chunk_size_tokens: int = Field(default=3000, description="Token size per chunk for splitting")
    chunk_overlap_tokens: int = Field(
        default=200, description="Token overlap between chunks"
    )
    allowed_extensions: list[str] = Field(
        default=[".pdf", ".docx"], description="Allowed file extensions"
    )

    @field_validator("allowed_extensions", mode="before")
    @classmethod
    def parse_extensions(cls, v: str | list[str]) -> list[str]:
        """Allow comma-separated string or list."""
        if isinstance(v, str):
            return [ext.strip().lower() for ext in v.split(",") if ext.strip()]
        return v

    # ── Rate Limiting ──────────────────────────────────────────────────────
    rate_limit_per_minute: int = Field(
        default=10, ge=1, description="Max API requests per minute per IP"
    )

    # ── Azure Key Vault ────────────────────────────────────────────────────
    azure_key_vault_url: str | None = Field(
        default=None, description="Azure Key Vault URL (optional, production)"
    )

    # ── Azure Blob Storage ─────────────────────────────────────────────────
    azure_storage_connection_string: str | None = Field(
        default=None, description="Azure Storage connection string (optional)"
    )
    azure_storage_container_name: str = Field(
        default="documents", description="Azure Blob Storage container name"
    )

    # ── Azure Application Insights ─────────────────────────────────────────
    applicationinsights_connection_string: str | None = Field(
        default=None, description="Azure Application Insights connection string"
    )

    # ── Server ─────────────────────────────────────────────────────────────
    host: str = Field(default="0.0.0.0", description="Server host")
    port: int = Field(default=8000, ge=1024, le=65535, description="Server port")
    workers: int = Field(default=4, ge=1, description="Number of Gunicorn worker processes")

    @property
    def max_file_size_bytes(self) -> int:
        """Return max file size in bytes."""
        return self.max_file_size_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        """Return True if running in production."""
        return self.app_env == "production"

    @property
    def openai_endpoint_str(self) -> str:
        """Return OpenAI endpoint as string."""
        return str(self.azure_openai_endpoint)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Return cached application settings.

    Uses LRU cache so Settings is only instantiated once per process.
    """
    return Settings()  # type: ignore[call-arg]
