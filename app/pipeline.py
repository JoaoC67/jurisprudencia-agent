from __future__ import annotations

import asyncio
import base64
import contextvars
import logging
import os
import random
import time
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
from anthropic import AsyncAnthropic
from anthropic.types import TextBlock

from app.settings import settings

logger = logging.getLogger("juris.pipeline")

_req_id: contextvars.ContextVar[str] = contextvars.ContextVar("juris_req_id", default="-")

SKILLS_DIR = Path(__file__).parent.parent / "skills"

# Railway não tem disco persistente por padrão: qualquer coisa gravada em
# base/cache/ some no próximo deploy/restart. Se um volume estiver montado
# (convenção RAILWAY_VOLUME_MOUNT_PATH), usamos ele; senão caímos no diretório
# local do repo e avisamos alto que o cache é efêmero.
_volume_mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
if _volume_mount:
    CACHE_DIR = Path(_volume_mount) / "cache"
else:
    CACHE_DIR = Path(__file__).parent.parent / "base" / "cache"
    logger.warning(
        "RAILWAY_VOLUME_MOUNT_PATH não definida — cache em %s é EFÊMERO "
        "(perdido a cada deploy/restart). Para persistir, anexe um volume no "
        "Railway e configure a env var apontando para o mount path.",
        CACHE_DIR,
    )

_CHAT_MAX_TOKENS = 4096
# session_id -> {"messages": [...], "last_active": float (monotonic)}
_CHAT_SESSIONS: dict[str, dict] = {}

_client: AsyncAnthropic | None = None


def get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=settings.claude_api_key)
    return _client


@lru_cache(maxsize=16)
def load_skill(name: str) -> str:
    path = SKILLS_DIR / name / "SKILL.md"
    if not path.exists():
        raise FileNotFoundError(f"Skill '{name}' não encontrada em {path}")
    return path.read_text(encoding="utf-8")


def _extract_text(content: list) -> str:
    """Extract all text from a Claude API response content list."""
    parts = []
    for block in content:
        if isinstance(block, TextBlock):
            parts.append(block.text)
        elif getattr(block, "type", None) == "text":
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
    return "\n\n".join(p for p in parts if p)


async def _retry_wait(rid: str, reason: str, attempt: int, base: int) -> None:
    """Logs a warning and sleeps with jitter. Raises on the last attempt."""
    if attempt >= settings.api_max_retries - 1:
        raise RuntimeError(f"[{rid}] {reason} — retries esgotados ({settings.api_max_retries}).")
    wait = base * (2 ** attempt) + random.uniform(0, base)
    logger.warning("[%s] %s, aguardando %.1fs (tentativa %d/%d)", rid, reason, wait, attempt + 1, settings.api_max_retries)
    await asyncio.sleep(wait)


async def _call_with_retry(
    *,
    system: str,
    messages: list[dict],
    tools: list[dict] | None = None,
    max_tokens: int,
) -> anthropic.types.Message:
    """Call Claude with exponential-backoff retry for transient errors."""
    rid = _req_id.get()
    kwargs: dict = dict(
        model=settings.claude_model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
        timeout=settings.api_timeout_seconds,
    )
    if tools:
        kwargs["tools"] = tools

    for attempt in range(settings.api_max_retries):
        try:
            return await get_client().messages.create(**kwargs)
        except anthropic.RateLimitError:
            await _retry_wait(rid, "rate limit", attempt, base=5)
        except anthropic.InternalServerError:
            await _retry_wait(rid, "erro interno Anthropic", attempt, base=2)
        except anthropic.APIConnectionError:
            await _retry_wait(rid, "erro de conexão", attempt, base=3)
        except anthropic.APITimeoutError:
            await _retry_wait(rid, "timeout", attempt, base=10)
        except anthropic.APIStatusError as exc:
            status = getattr(exc, "status_code", 0)
            if status in (503, 529):
                await _retry_wait(rid, f"HTTP {status} transitório", attempt, base=15)
            else:
                raise

    raise RuntimeError(f"[{rid}] _call_with_retry esgotou sem retornar nem lançar.")


async def call_claude_with_search(
    system: str,
    user_prompt: str,
    max_tokens: int = 16000,
) -> tuple[str, dict]:
    """
    Run an agentic Claude session with the web_search_20250305 built-in tool.

    web_search_20250305 is server-side: Anthropic executes searches internally
    and the final response has stop_reason="end_turn" with results embedded.
    The loop below is a safety net for any tool_use turns that might occur.
    """
    rid = _req_id.get()
    messages: list[dict] = [{"role": "user", "content": user_prompt}]
    tools: list[dict] = [
        {
            "type": "web_search_20250305",
            "name": "web_search",
            "max_uses": settings.web_search_max_uses,
        }
    ]
    total_input = 0
    total_output = 0
    last_content: list = []

    for turn in range(20):  # hard cap — prevents runaway loops
        resp = await _call_with_retry(system=system, messages=messages, tools=tools, max_tokens=max_tokens)
        total_input += resp.usage.input_tokens
        total_output += resp.usage.output_tokens
        last_content = list(resp.content)

        logger.debug(
            "[%s] turno %d: stop_reason=%s tokens=%d/%d",
            rid, turn, resp.stop_reason, resp.usage.input_tokens, resp.usage.output_tokens,
        )

        if resp.stop_reason in ("end_turn", "max_tokens"):
            if resp.stop_reason == "max_tokens":
                logger.warning("[%s] max_tokens=%d atingido — resposta pode estar truncada.", rid, max_tokens)
            break

        # web_search_20250305 é server-side: a Anthropic executa a busca internamente
        # e a resposta final vem com stop_reason="end_turn" já com os resultados
        # embutidos. Um stop_reason="tool_use" aqui seria inesperado — e simular um
        # tool_result vazio para "empurrar" o modelo adiante arriscaria produzir uma
        # resposta jurídica sobre uma pesquisa que na prática não aconteceu. Preferimos
        # parar e sinalizar alto a continuar silenciosamente com dado fabricado.
        logger.error(
            "[%s] stop_reason inesperado '%s' (esperado end_turn/max_tokens) — "
            "encerrando sem fabricar tool_result.", rid, resp.stop_reason,
        )
        break

    return _extract_text(last_content), {"input_tokens": total_input, "output_tokens": total_output}


def _save_cache(slug: str, content: str) -> None:
    """Persist result to base/cache — best-effort, never raises."""
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        today = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d")
        (CACHE_DIR / f"{slug}-{today}.md").write_text(content, encoding="utf-8")
    except Exception:
        logger.debug("Cache não salvo (não crítico).", exc_info=True)


async def run_pesquisa(prompts: list[str]) -> tuple[str, dict]:
    """Run jurisprudência research for one or more structured prompts."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Pesquisa jurisprudencial: %d prompt(s)", rid, len(prompts))

    system = load_skill("jurisprudencia")
    sep = "\n\n" + "─" * 60 + "\n\n"
    user_prompt = (
        f"Execute a pesquisa jurisprudencial para os {len(prompts)} prompt(s) abaixo, na ordem.\n\n"
        + sep.join(prompts)
    )

    text, usage = await call_claude_with_search(system=system, user_prompt=user_prompt)
    logger.info("[%s] Pesquisa concluída em %.1fs | %d+%d tokens", rid, time.monotonic() - t0, usage["input_tokens"], usage["output_tokens"])
    _save_cache(f"pesquisa-{rid}", text)
    return text, usage


async def run_analise(documento: str) -> tuple[str, dict]:
    """Analyze a legal document (plain text). No web search needed."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Análise texto: %d chars", rid, len(documento))

    system = load_skill("analisa-documento-juridico")
    resp = await _call_with_retry(
        system=system,
        messages=[{"role": "user", "content": f"Analise o documento jurídico abaixo e execute todos os passos da skill.\n\n{documento}"}],
        max_tokens=20000,
    )
    text = _extract_text(list(resp.content))
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    if resp.stop_reason == "max_tokens":
        logger.warning("[%s] max_tokens atingido — resposta truncada.", rid)
    logger.info("[%s] Análise texto concluída em %.1fs", rid, time.monotonic() - t0)
    _save_cache(f"analise-texto-{rid}", text)
    return text, usage


async def run_analise_pdf(file_bytes: bytes) -> tuple[str, dict]:
    """Analyze a legal document from PDF bytes. No web search needed."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Análise PDF: %.1f KB", rid, len(file_bytes) / 1024)

    system = load_skill("analisa-documento-juridico")
    b64 = base64.standard_b64encode(file_bytes).decode()
    resp = await _call_with_retry(
        system=system,
        messages=[{
            "role": "user",
            "content": [
                {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}},
                {"type": "text", "text": "Analise o documento jurídico acima e execute todos os passos da skill."},
            ],
        }],
        max_tokens=20000,
    )
    text = _extract_text(list(resp.content))
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    if resp.stop_reason == "max_tokens":
        logger.warning("[%s] max_tokens atingido — resposta truncada.", rid)
    logger.info("[%s] Análise PDF concluída em %.1fs", rid, time.monotonic() - t0)
    _save_cache(f"analise-pdf-{rid}", text)
    return text, usage


def _new_session(first_user_content: list[dict]) -> str:
    """Create a chat session seeded with the document as the first cached user turn."""
    session_id = uuid.uuid4().hex[:12]
    _CHAT_SESSIONS[session_id] = {
        "messages": [{"role": "user", "content": first_user_content}],
        "last_active": time.monotonic(),
    }
    return session_id


def purge_expired_chat_sessions() -> int:
    """Remove sessões inativas há mais de settings.chat_session_ttl_seconds. Retorna quantas."""
    cutoff = time.monotonic() - settings.chat_session_ttl_seconds
    expired = [sid for sid, s in _CHAT_SESSIONS.items() if s["last_active"] < cutoff]
    for sid in expired:
        del _CHAT_SESSIONS[sid]
    return len(expired)


async def _run_chat_turn(session_id: str) -> tuple[str, dict]:
    """Call Claude with the full session history and append the assistant reply."""
    rid = _req_id.get()
    session = _CHAT_SESSIONS[session_id]
    session["last_active"] = time.monotonic()
    messages = session["messages"]
    system = load_skill("conversa-juridica")

    resp = await _call_with_retry(system=system, messages=messages, max_tokens=_CHAT_MAX_TOKENS)
    text = _extract_text(list(resp.content))
    usage = {
        "input_tokens": resp.usage.input_tokens,
        "cache_creation_tokens": getattr(resp.usage, "cache_creation_input_tokens", 0) or 0,
        "cache_read_tokens": getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
        "output_tokens": resp.usage.output_tokens,
    }
    if resp.stop_reason == "max_tokens":
        logger.warning("[%s] chat %s: max_tokens atingido — resposta truncada.", rid, session_id)

    messages.append({"role": "assistant", "content": text})
    return text, usage


async def start_chat_texto(documento: str) -> tuple[str, str, dict]:
    """Start a chat session seeded with a plain-text legal document."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Iniciando chat (texto): %d chars", rid, len(documento))

    content = [{
        "type": "text",
        "text": f"Documento jurídico carregado nesta sessão:\n\n{documento}\n\n"
                f"Apresente-se brevemente e resuma em poucas linhas do que trata o "
                f"documento, convidando o usuário a fazer perguntas.",
        "cache_control": {"type": "ephemeral"},
    }]
    session_id = _new_session(content)
    text, usage = await _run_chat_turn(session_id)
    logger.info("[%s] Chat %s iniciado em %.1fs", rid, session_id, time.monotonic() - t0)
    return session_id, text, usage


async def start_chat_pdf(file_bytes: bytes) -> tuple[str, str, dict]:
    """Start a chat session seeded with a PDF legal document."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Iniciando chat (PDF): %.1f KB", rid, len(file_bytes) / 1024)

    b64 = base64.standard_b64encode(file_bytes).decode()
    content = [
        {
            "type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
            "cache_control": {"type": "ephemeral"},
        },
        {
            "type": "text",
            "text": "Documento jurídico acima carregado nesta sessão. Apresente-se "
                    "brevemente e resuma em poucas linhas do que trata o documento, "
                    "convidando o usuário a fazer perguntas.",
        },
    ]
    session_id = _new_session(content)
    text, usage = await _run_chat_turn(session_id)
    logger.info("[%s] Chat %s iniciado em %.1fs", rid, session_id, time.monotonic() - t0)
    return session_id, text, usage


async def send_chat_message(session_id: str, pergunta: str) -> tuple[str, dict]:
    """Send a follow-up question in an existing chat session."""
    if session_id not in _CHAT_SESSIONS:
        raise KeyError(session_id)

    rid = _req_id.get()
    t0 = time.monotonic()
    _CHAT_SESSIONS[session_id]["messages"].append({"role": "user", "content": pergunta})
    text, usage = await _run_chat_turn(session_id)
    logger.info("[%s] Chat %s respondido em %.1fs", rid, session_id, time.monotonic() - t0)
    return text, usage


def end_chat_session(session_id: str) -> bool:
    """Discard a chat session's history. Returns False if it didn't exist."""
    return _CHAT_SESSIONS.pop(session_id, None) is not None
