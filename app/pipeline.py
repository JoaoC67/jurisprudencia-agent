import asyncio
import contextvars
import logging
import random
import time
from functools import lru_cache
from pathlib import Path

import anthropic
from anthropic import AsyncAnthropic
from anthropic.types import TextBlock

from app.settings import settings

logger = logging.getLogger("juris.pipeline")

_req_id: contextvars.ContextVar[str] = contextvars.ContextVar("juris_req_id", default="-")

SKILLS_DIR = Path(__file__).parent.parent / "skills"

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
    """Extract all TextBlock content from a response content list."""
    parts = []
    for block in content:
        if isinstance(block, TextBlock):
            parts.append(block.text)
        elif hasattr(block, "type") and block.type == "text" and hasattr(block, "text"):
            parts.append(block.text)
    return "\n\n".join(parts)


async def call_claude_with_search(
    system: str,
    user_prompt: str,
    max_tokens: int = 16000,
) -> tuple[str, dict]:
    """
    Call Claude with web_search_20250305 built-in tool.

    The API executes searches server-side; Claude's final text is returned.
    Returns (response_text, usage_dict).
    """
    rid = _req_id.get()
    effective_timeout = settings.api_timeout_seconds
    max_retries = settings.api_max_retries

    messages: list[dict] = [{"role": "user", "content": user_prompt}]
    tools: list[dict] = [
        {
            "type": "web_search_20250305",
            "name": "web_search",
            "max_uses": settings.web_search_max_uses,
        }
    ]

    total_input_tokens = 0
    total_output_tokens = 0

    # Agentic loop: continue until stop_reason is "end_turn" or we exhaust retries.
    for turn in range(20):  # safety cap at 20 turns
        for attempt in range(max_retries):
            try:
                resp = await get_client().messages.create(
                    model=settings.claude_model,
                    max_tokens=max_tokens,
                    system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                    tools=tools,
                    messages=messages,
                    timeout=effective_timeout,
                )
                break  # success
            except anthropic.RateLimitError:
                wait = (5 * (2 ** attempt)) + random.uniform(0, 5)
                logger.warning("[%s] Rate limit, aguardando %.1fs (tentativa %d/%d)", rid, wait, attempt + 1, max_retries)
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait)
                else:
                    raise
            except anthropic.InternalServerError:
                wait = (2 * (2 ** attempt)) + random.uniform(0, 2)
                logger.warning("[%s] Erro interno Anthropic, retry em %.1fs", rid, wait)
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait)
                else:
                    raise
            except anthropic.APIConnectionError:
                wait = (3 * (2 ** attempt)) + random.uniform(0, 3)
                logger.warning("[%s] Erro de conexão, retry em %.1fs", rid, wait)
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait)
                else:
                    raise
            except anthropic.APITimeoutError:
                wait = (10 * (2 ** attempt)) + random.uniform(0, 10)
                logger.warning("[%s] Timeout Anthropic, retry em %.1fs", rid, wait)
                if attempt < max_retries - 1:
                    await asyncio.sleep(wait)
                else:
                    raise
            except anthropic.APIStatusError as exc:
                status = getattr(exc, "status_code", 0)
                if status in (503, 529):
                    wait = (15 * (2 ** attempt)) + random.uniform(0, 15)
                    logger.warning("[%s] HTTP %d transitório, retry em %.1fs", rid, status, wait)
                    if attempt < max_retries - 1:
                        await asyncio.sleep(wait)
                    else:
                        raise
                else:
                    raise

        total_input_tokens += resp.usage.input_tokens
        total_output_tokens += resp.usage.output_tokens

        logger.debug(
            "[%s] Turno %d: stop_reason=%s, %d input tokens, %d output tokens",
            rid, turn, resp.stop_reason, resp.usage.input_tokens, resp.usage.output_tokens,
        )

        if resp.stop_reason == "end_turn":
            text = _extract_text(resp.content)
            usage = {"input_tokens": total_input_tokens, "output_tokens": total_output_tokens}
            return text, usage

        if resp.stop_reason == "tool_use":
            # Add assistant message and process tool results for client-side tools.
            # web_search_20250305 is server-side (Anthropic handles it),
            # but we still need to close the loop for any client-side tool_use blocks.
            assistant_content = [block.model_dump() if hasattr(block, "model_dump") else block for block in resp.content]
            messages.append({"role": "assistant", "content": assistant_content})

            tool_results = []
            for block in resp.content:
                block_type = getattr(block, "type", None)
                if block_type == "tool_use":
                    tool_name = getattr(block, "name", "")
                    tool_id = getattr(block, "id", "")
                    # web_search is server-side — return empty result to signal completion.
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": f"[{tool_name} executado pelo servidor Anthropic]",
                    })

            if tool_results:
                messages.append({"role": "user", "content": tool_results})
            else:
                # No tool_use blocks found despite stop_reason=tool_use — bail out.
                logger.warning("[%s] stop_reason=tool_use mas nenhum tool_use block encontrado.", rid)
                break
            continue

        # stop_reason == "max_tokens" or unexpected
        if resp.stop_reason == "max_tokens":
            logger.warning("[%s] Claude atingiu max_tokens=%d — resposta pode estar truncada.", rid, max_tokens)
            text = _extract_text(resp.content)
            usage = {"input_tokens": total_input_tokens, "output_tokens": total_output_tokens}
            return text, usage

        logger.warning("[%s] Stop reason inesperado: %s", rid, resp.stop_reason)
        break

    text = _extract_text(messages[-1].get("content", []) if messages else [])
    usage = {"input_tokens": total_input_tokens, "output_tokens": total_output_tokens}
    return text, usage


async def run_pesquisa(prompts: list[str]) -> tuple[str, dict]:
    """Run jurisprudencia research for a list of structured prompts."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Iniciando pesquisa jurisprudencial (%d prompts)", rid, len(prompts))

    system = load_skill("jurisprudencia")
    prompt_text = (
        f"Execute a pesquisa jurisprudencial para os {len(prompts)} prompt(s) abaixo.\n\n"
        + "\n\n---\n\n".join(prompts)
    )

    text, usage = await call_claude_with_search(system=system, user_prompt=prompt_text, max_tokens=16000)
    logger.info("[%s] Pesquisa concluída em %.1fs | %d+%d tokens", rid, time.monotonic() - t0, usage["input_tokens"], usage["output_tokens"])
    return text, usage


async def run_analise(documento: str) -> tuple[str, dict]:
    """Analyze a legal document and generate research prompts."""
    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Iniciando análise de documento jurídico (%d chars)", rid, len(documento))

    system = load_skill("analisa-documento-juridico")
    prompt_text = f"Analise o documento jurídico abaixo e execute todos os passos da skill.\n\n{documento}"

    # Document analysis doesn't need web search
    text, usage = await call_claude_with_search(system=system, user_prompt=prompt_text, max_tokens=8192)
    logger.info("[%s] Análise concluída em %.1fs", rid, time.monotonic() - t0)
    return text, usage


async def run_analise_pdf(file_bytes: bytes) -> tuple[str, dict]:
    """Analyze a legal document from PDF bytes."""
    import base64

    rid = _req_id.get()
    t0 = time.monotonic()
    logger.info("[%s] Iniciando análise de PDF jurídico (%.1f KB)", rid, len(file_bytes) / 1024)

    system = load_skill("analisa-documento-juridico")
    b64 = base64.standard_b64encode(file_bytes).decode()
    user_content: list[dict] = [
        {
            "type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": b64},
        },
        {"type": "text", "text": "Analise o documento jurídico acima e execute todos os passos da skill."},
    ]

    for attempt in range(settings.api_max_retries):
        try:
            resp = await get_client().messages.create(
                model=settings.claude_model,
                max_tokens=8192,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user_content}],
                timeout=settings.api_timeout_seconds,
            )
            break
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError, anthropic.APITimeoutError):
            if attempt < settings.api_max_retries - 1:
                await asyncio.sleep(5 * (2 ** attempt))
            else:
                raise

    text = _extract_text(resp.content)
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    logger.info("[%s] Análise PDF concluída em %.1fs", rid, time.monotonic() - t0)
    return text, usage
