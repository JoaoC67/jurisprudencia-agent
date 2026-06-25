from __future__ import annotations

import asyncio
import base64
import contextvars
import logging
import random
import time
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
CACHE_DIR = Path(__file__).parent.parent / "base" / "cache"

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


def _to_dict(block) -> dict:
    """Serialize a content block to a plain dict for the messages array."""
    if hasattr(block, "model_dump"):
        return block.model_dump()
    return dict(getattr(block, "__dict__", {}))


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

        if resp.stop_reason == "tool_use":
            # web_search_20250305 is server-side and should not reach here.
            # If it does, we acknowledge each tool_use with an empty result so Claude
            # can continue — we never fabricate search results.
            tool_blocks = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
            if not tool_blocks:
                logger.warning("[%s] tool_use stop sem blocks — encerrando.", rid)
                break
            messages.append({"role": "assistant", "content": [_to_dict(b) for b in resp.content]})
            messages.append({
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": getattr(b, "id", ""), "content": ""}
                    for b in tool_blocks
                ],
            })
            logger.info("[%s] tool_use para %d block(s) — continuando com resultado vazio.", rid, len(tool_blocks))
            continue

        logger.warning("[%s] stop_reason inesperado '%s' — encerrando.", rid, resp.stop_reason)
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
        max_tokens=8192,
    )
    text = _extract_text(list(resp.content))
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    logger.info("[%s] Análise texto concluída em %.1fs", rid, time.monotonic() - t0)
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
        max_tokens=8192,
    )
    text = _extract_text(list(resp.content))
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    logger.info("[%s] Análise PDF concluída em %.1fs", rid, time.monotonic() - t0)
    return text, usage
