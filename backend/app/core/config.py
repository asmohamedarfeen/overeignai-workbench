"""Application configuration using Pydantic BaseSettings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime configuration for SovereignAI Workbench."""

    model_config = SettingsConfigDict(
        env_prefix="SOVEREIGN_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="SovereignAI Workbench")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434/v1")
    models_registry_path: Path = Field(
        default_factory=lambda: _REPO_ROOT / "models" / "registry" / "models.yaml"
    )
    max_agent_steps: int = Field(default=6, ge=1, le=50)
    audit_log_path: Path = Field(default_factory=lambda: Path("logs/audit.jsonl"))
    session_db_path: Path = Field(
        default_factory=lambda: _REPO_ROOT / "data" / "workbench.db"
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton."""
    return Settings()
