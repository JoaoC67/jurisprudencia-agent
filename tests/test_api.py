from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
import app.security as security_module
from app.settings import settings


@pytest.fixture()
def client():
    with TestClient(main_module.app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Cada teste começa com o contador de rate limit zerado."""
    security_module._hits.clear()
    yield
    security_module._hits.clear()


def test_health_is_always_open(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_pesquisar_sem_prompts_e_sem_query_retorna_422(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    resp = client.post("/pesquisar", json={})
    assert resp.status_code == 422


def test_pesquisar_exige_api_key_quando_configurada(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "segredo-de-teste")
    resp = client.post("/pesquisar", json={"query": "teste"})
    assert resp.status_code == 401


def test_pesquisar_aceita_api_key_correta(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "segredo-de-teste")
    monkeypatch.setattr(
        main_module, "run_pesquisa", AsyncMock(return_value=("relatório fake", {"input_tokens": 1, "output_tokens": 1}))
    )
    resp = client.post(
        "/pesquisar",
        json={"query": "teste"},
        headers={"X-API-Key": "segredo-de-teste"},
    )
    assert resp.status_code == 200
    assert resp.json()["relatorio"] == "relatório fake"


def test_pesquisar_rejeita_api_key_errada(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "segredo-de-teste")
    resp = client.post(
        "/pesquisar",
        json={"query": "teste"},
        headers={"X-API-Key": "chave-errada"},
    )
    assert resp.status_code == 401


def test_pesquisar_mais_de_10_prompts_retorna_422(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    resp = client.post("/pesquisar", json={"prompts": ["p"] * 11})
    assert resp.status_code == 422


def test_rate_limit_bloqueia_apos_limite(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    monkeypatch.setattr(
        main_module, "run_pesquisa", AsyncMock(return_value=("ok", {"input_tokens": 1, "output_tokens": 1}))
    )

    r1 = client.post("/pesquisar", json={"query": "a"})
    r2 = client.post("/pesquisar", json={"query": "a"})
    r3 = client.post("/pesquisar", json={"query": "a"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429


def test_analisar_texto_vazio_retorna_422(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    resp = client.post("/analisar/texto", json={"texto": "   "})
    assert resp.status_code == 422


def test_chat_mensagem_sessao_inexistente_retorna_404(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    resp = client.post("/chat/mensagem", json={"session_id": "nao-existe", "pergunta": "oi"})
    assert resp.status_code == 404


def test_chat_encerrar_sessao_inexistente_retorna_404(client, monkeypatch):
    monkeypatch.setattr(settings, "agent_api_key", "")
    resp = client.delete("/chat/nao-existe")
    assert resp.status_code == 404
