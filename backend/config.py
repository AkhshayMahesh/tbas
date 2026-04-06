from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator
from functools import lru_cache


class Settings(BaseSettings):
    """
    Central application settings loaded from `.env`.

    Notes:
    - Startup MUST fail fast with a clear message if Tally host is missing or both LLM keys are missing.
    """

    # --- Tally XML Gateway ---
    TALLY_HOST: str
    TALLY_PORT: int = 9000
    TALLY_TIMEOUT_SECONDS: int = 15

    # --- OCR ---
    OCR_PROVIDER: Literal["mistral", "tesseract"] = "mistral"
    MISTRAL_API_KEY: Optional[str] = None

    # --- LLM ---
    LLM_PROVIDER: Literal["gemini", "openai"] = "gemini"
    GEMINI_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    LLM_MODEL_GEMINI: str = "gemini-1.5-flash"
    LLM_MODEL_OPENAI: str = "gpt-4o-mini"
    GROQ_API_KEY: str = None

    # --- Fuzzy Matching Thresholds ---
    FUZZY_AUTO_ACCEPT: int = Field(default=92, ge=0, le=100)
    FUZZY_SHOW_CANDIDATES: int = Field(default=72, ge=0, le=100)

    # --- App ---
    BACKEND_PORT: int = 8000
    DATABASE_URL: str = "sqlite:///./tbas.db"
    LOG_LEVEL: str = "INFO"
    MAX_UPLOAD_SIZE_MB: int = 20

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _validate_required_keys(self) -> "Settings":
        if not self.TALLY_HOST:
            raise ValueError(
                "Missing required setting `TALLY_HOST`. Please set it in `.env` (example: `http://localhost`)."
            )

        # Per PRD: refuse to start if Tally is missing or both LLM API keys are missing.
        if not self.GEMINI_API_KEY and not self.OPENAI_API_KEY:
            raise ValueError(
                "Missing required LLM keys: set either `GEMINI_API_KEY` (primary) or `OPENAI_API_KEY` (fallback) in `.env`."
            )

        if self.OCR_PROVIDER == "mistral" and not self.MISTRAL_API_KEY:
            raise ValueError(
                "OCR_PROVIDER is set to `mistral` but `MISTRAL_API_KEY` is missing. Either set it or switch OCR_PROVIDER to `tesseract`."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Lazily construct Settings so importing modules doesn't immediately
    fail in environments without a configured `.env`.
    """
    return Settings()


