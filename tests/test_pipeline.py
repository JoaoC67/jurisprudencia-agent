import time

import pytest

from app import pipeline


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
