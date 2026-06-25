from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    claude_api_key: str = ""
    claude_model: str = "claude-sonnet-4-6"
    api_timeout_seconds: float = 300.0
    api_max_retries: int = 3
    web_search_max_uses: int = 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("claude_model")
    @classmethod
    def _validate_model(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("CLAUDE_MODEL não pode ser vazio")
        return v.strip()

    @field_validator("api_max_retries")
    @classmethod
    def _validate_retries(cls, v: int) -> int:
        if v < 1:
            raise ValueError("API_MAX_RETRIES deve ser >= 1")
        if v > 10:
            raise ValueError("API_MAX_RETRIES deve ser <= 10")
        return v

    @field_validator("api_timeout_seconds")
    @classmethod
    def _validate_timeout(cls, v: float) -> float:
        if v < 30:
            raise ValueError("API_TIMEOUT_SECONDS deve ser >= 30 (pesquisa jurídica leva tempo)")
        if v > 600:
            raise ValueError("API_TIMEOUT_SECONDS deve ser <= 600")
        return v

    @field_validator("web_search_max_uses")
    @classmethod
    def _validate_search_uses(cls, v: int) -> int:
        if v < 1 or v > 100:
            raise ValueError("WEB_SEARCH_MAX_USES deve estar entre 1 e 100")
        return v


settings = Settings()
