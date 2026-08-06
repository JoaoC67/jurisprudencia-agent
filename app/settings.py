from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    claude_api_key: str = ""
    claude_model: str = "claude-sonnet-4-6"
    api_timeout_seconds: float = 300.0
    api_max_retries: int = 3
    web_search_max_uses: int = 30
    web_fetch_max_uses: int = 30

    # Chave exigida no header `X-API-Key` para todas as rotas exceto /health.
    # Vazio = sem autenticação (aceitável só em dev local; um WARNING é logado no startup).
    agent_api_key: str = ""

    # Janela deslizante simples de rate limit, por chave/IP, nas rotas que chamam a Anthropic.
    rate_limit_per_minute: int = 20

    # Sessões de chat em memória são descartadas após esse tempo de inatividade.
    chat_session_ttl_seconds: int = 7200  # 2h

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

    @field_validator("web_fetch_max_uses")
    @classmethod
    def _validate_fetch_uses(cls, v: int) -> int:
        if v < 1 or v > 100:
            raise ValueError("WEB_FETCH_MAX_USES deve estar entre 1 e 100")
        return v

    @field_validator("rate_limit_per_minute")
    @classmethod
    def _validate_rate_limit(cls, v: int) -> int:
        if v < 1:
            raise ValueError("RATE_LIMIT_PER_MINUTE deve ser >= 1")
        return v

    @field_validator("chat_session_ttl_seconds")
    @classmethod
    def _validate_chat_ttl(cls, v: int) -> int:
        if v < 60:
            raise ValueError("CHAT_SESSION_TTL_SECONDS deve ser >= 60")
        return v


settings = Settings()
