import time
import types
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from anthropic.types import TextBlock

from app import pipeline


def _fake_resp(stop_reason: str, text: str, input_tokens: int = 1, output_tokens: int = 1):
    return types.SimpleNamespace(
        stop_reason=stop_reason,
        content=[TextBlock(type="text", text=text)],
        usage=types.SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def test_load_skill_reads_all_required_skills():
    for name in ("jurisprudencia", "analisa-documento-juridico", "conversa-juridica"):
        text = pipeline.load_skill(name)
        assert text.strip(), f"skill '{name}' carregou vazia"


def test_load_skill_missing_raises():
    with pytest.raises(FileNotFoundError):
        pipeline.load_skill("essa-skill-nao-existe")


def test_purge_expired_chat_sessions_removes_only_stale(monkeypatch):
    pipeline._CHAT_SESSIONS.clear()
    now = time.monotonic()
    pipeline._CHAT_SESSIONS["fresh"] = {"messages": [], "last_active": now}
    pipeline._CHAT_SESSIONS["stale"] = {"messages": [], "last_active": now - 999_999}

    removed = pipeline.purge_expired_chat_sessions()

    assert removed == 1
    assert "fresh" in pipeline._CHAT_SESSIONS
    assert "stale" not in pipeline._CHAT_SESSIONS


def test_end_chat_session_returns_false_when_absent():
    assert pipeline.end_chat_session("nao-existe-123") is False


@pytest.mark.asyncio
async def test_call_claude_with_search_continua_apos_pause_turn(monkeypatch):
    """pause_turn não é um erro: o loop deve reenviar o conteúdo pausado e continuar."""
    calls = []

    async def _fake_call_with_retry(*, system, messages, tools=None, max_tokens):
        calls.append([dict(m) for m in messages])
        if len(calls) == 1:
            return _fake_resp("pause_turn", "parte 1 (pausada)", input_tokens=10, output_tokens=5)
        return _fake_resp("end_turn", "parte 2 (final)", input_tokens=3, output_tokens=2)

    monkeypatch.setattr(pipeline, "_call_with_retry", _fake_call_with_retry)

    text, usage = await pipeline.call_claude_with_search(system="sys", user_prompt="pesquise X")

    assert len(calls) == 2, "deveria ter feito um segundo turno após o pause_turn"
    assert calls[1][-1]["role"] == "assistant", "o turno pausado deve ser reenviado como assistant antes de continuar"
    assert text == "parte 2 (final)"
    assert usage == {"input_tokens": 13, "output_tokens": 7}


@pytest.mark.asyncio
async def test_call_claude_with_search_refusal_levanta_erro(monkeypatch):
    async def _fake_call_with_retry(*, system, messages, tools=None, max_tokens):
        return _fake_resp("refusal", "")

    monkeypatch.setattr(pipeline, "_call_with_retry", _fake_call_with_retry)

    with pytest.raises(RuntimeError, match="refusal"):
        await pipeline.call_claude_with_search(system="sys", user_prompt="pesquise X")


@pytest.mark.asyncio
async def test_call_claude_with_search_context_exceeded_levanta_erro(monkeypatch):
    async def _fake_call_with_retry(*, system, messages, tools=None, max_tokens):
        return _fake_resp("model_context_window_exceeded", "")

    monkeypatch.setattr(pipeline, "_call_with_retry", _fake_call_with_retry)

    with pytest.raises(RuntimeError, match="[Jj]anela de contexto"):
        await pipeline.call_claude_with_search(system="sys", user_prompt="pesquise X")


def test_cache_stub_e_deterministico_e_sensivel_ao_conteudo():
    prompts_a = ["PROMPT DE PESQUISA #1 — TEMA X\n\nCONTEXTO: mesma coisa"]
    prompts_b = ["PROMPT DE PESQUISA #1 — TEMA X\n\nCONTEXTO: coisa diferente"]

    assert pipeline._cache_stub_for_prompts(prompts_a) == pipeline._cache_stub_for_prompts(list(prompts_a))
    assert pipeline._cache_stub_for_prompts(prompts_a) != pipeline._cache_stub_for_prompts(prompts_b)


@pytest.mark.asyncio
async def test_run_pesquisa_usa_cache_valido_sem_chamar_claude(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CACHE_DIR", tmp_path)
    prompts = ["PROMPT DE PESQUISA #1 — TEMA CACHE\n\nCONTEXTO: teste de cache"]
    stub = pipeline._cache_stub_for_prompts(prompts)
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d")
    (tmp_path / f"{stub}-{today}.md").write_text("relatório em cache", encoding="utf-8")

    async def _boom(**kwargs):
        raise AssertionError("não deveria chamar a Anthropic quando há cache válido")

    monkeypatch.setattr(pipeline, "call_claude_with_search", _boom)

    text, usage = await pipeline.run_pesquisa(prompts)

    assert text == "relatório em cache"
    assert usage["cache_hit"] is True


@pytest.mark.asyncio
async def test_run_pesquisa_ignora_cache_expirado(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "CACHE_DIR", tmp_path)
    prompts = ["PROMPT DE PESQUISA #1 — TEMA VELHO\n\nCONTEXTO: teste de expiração"]
    stub = pipeline._cache_stub_for_prompts(prompts)
    (tmp_path / f"{stub}-2000-01-01.md").write_text("relatório velho demais", encoding="utf-8")

    async def _fake_search(**kwargs):
        return "relatório novo", {"input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(pipeline, "call_claude_with_search", _fake_search)

    text, usage = await pipeline.run_pesquisa(prompts)

    assert text == "relatório novo"
    assert usage["cache_hit"] is False
