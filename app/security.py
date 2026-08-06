from __future__ import annotations

import logging
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from fastapi.security import APIKeyHeader

from app.settings import settings

logger = logging.getLogger("juris.security")

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# client_id -> timestamps (monotonic) das requisições na última janela de 60s
_RATE_WINDOW_SECONDS = 60.0
_hits: dict[str, deque] = defaultdict(deque)


def warn_if_open() -> None:
    """Loga um aviso alto no startup se o serviço estiver sem autenticação."""
    if not settings.agent_api_key:
        logger.warning(
            "AGENT_API_KEY não configurada — todas as rotas estão ABERTAS. "
            "Configure AGENT_API_KEY no Railway antes de expor este serviço."
        )


async def require_api_key(request: Request) -> str:
    """
    Dependency que exige o header `X-API-Key` quando AGENT_API_KEY está configurada.
    Retorna um identificador de cliente (a própria key, ou o IP quando aberto) usado
    também para o rate limit.
    """
    if not settings.agent_api_key:
        # Sem chave configurada: modo aberto (dev local). Usa o IP como client_id.
        return request.client.host if request.client else "anonymous"

    provided = await _api_key_header(request)
    if not provided or provided != settings.agent_api_key:
        raise HTTPException(status_code=401, detail="X-API-Key ausente ou inválida.")
    return provided


def enforce_rate_limit(client_id: str) -> None:
    """Janela deslizante simples de N requisições por minuto, por client_id."""
    now = time.monotonic()
    q = _hits[client_id]
    cutoff = now - _RATE_WINDOW_SECONDS
    while q and q[0] < cutoff:
        q.popleft()

    if len(q) >= settings.rate_limit_per_minute:
        raise HTTPException(
            status_code=429,
            detail=f"Limite de {settings.rate_limit_per_minute} requisições/min excedido. Tente novamente em instantes.",
        )
    q.append(now)


async def require_api_key_and_rate_limit(request: Request) -> str:
    """Combina autenticação + rate limit numa única dependency para as rotas custosas."""
    client_id = await require_api_key(request)
    enforce_rate_limit(client_id)
    return client_id
