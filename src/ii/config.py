from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-driven configuration.

    Field names map to upper-case environment variables (DATABASE_URL, SEC_USER_AGENT, ...).
    Values are read from the process environment first, then from .env at the repo root.
    """

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = "postgresql://ii:ii@localhost:5433/ii"
    data_dir: Path = REPO_ROOT / "data"

    sec_user_agent: str = "IntelligentInvestor/0.1 (contact: you@example.com)"
    sec_rate_limit_rps: float = 8.0

    fred_api_key: str | None = None

    gemini_api_key: str | None = None
    openrouter_api_key: str | None = None
    groq_api_key: str | None = None
    ollama_host: str = "http://localhost:11434"
    llm_provider_order: str = "gemini,openrouter,groq,ollama"
    gemini_model: str = "gemini-2.5-flash"
    openrouter_model: str = "google/gemini-2.5-flash"
    groq_model: str = "llama-3.3-70b-versatile"
    ollama_model: str = "gemma4:e2b"

    log_level: str = "INFO"

    @field_validator("data_dir")
    @classmethod
    def _absolute_data_dir(cls, value: Path) -> Path:
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def universe_dir(self) -> Path:
        return self.data_dir / "universe"

    @property
    def config_dir(self) -> Path:
        return REPO_ROOT / "config"

    @property
    def sql_dir(self) -> Path:
        return REPO_ROOT / "sql"

    @property
    def seed_csv(self) -> Path:
        return self.universe_dir / "USmarkcapCompanies.csv"

    @property
    def llm_providers(self) -> list[str]:
        return [p.strip() for p in self.llm_provider_order.split(",") if p.strip()]

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.raw_dir, self.universe_dir, self.data_dir / "logs"):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
