# jurisprudencia-agent

API FastAPI que expõe as skills `jurisprudencia`, `analisa-documento-juridico` e
`conversa-juridica` (em `skills/`) via chamadas à API da Anthropic. Deploy no
Railway via Docker (`Dockerfile` + `railway.toml`).

## Rodando localmente

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # preencha CLAUDE_API_KEY
.venv/bin/uvicorn app.main:app --reload
```

## Testes

```bash
.venv/bin/pytest tests/ -v
```

Os testes não fazem chamadas reais à Anthropic (mockam `run_pesquisa` etc.) e
sobrescrevem `CLAUDE_API_KEY`/`AGENT_API_KEY` via `tests/conftest.py`, então
não dependem do `.env` local.

## Variáveis de ambiente

| Variável | Obrigatória | Default | Descrição |
|---|---|---|---|
| `CLAUDE_API_KEY` | sim | — | Chave da API Anthropic. Sem ela o serviço sobe mas todas as rotas retornam 503. |
| `CLAUDE_MODEL` | não | `claude-sonnet-4-6` | Modelo usado em todas as chamadas. |
| `AGENT_API_KEY` | **recomendado em produção** | vazio (aberto) | Se definida, todas as rotas exceto `/health` exigem o header `X-API-Key` com esse valor. **Sem essa variável o serviço fica público** — configure antes de expor a URL do Railway. |
| `RATE_LIMIT_PER_MINUTE` | não | `20` | Limite de requisições/min por chave (ou por IP, se `AGENT_API_KEY` não estiver configurada) nas rotas que chamam a Anthropic. |
| `CHAT_SESSION_TTL_SECONDS` | não | `7200` (2h) | Sessões de chat inativas por esse tempo são descartadas da memória automaticamente. |
| `RAILWAY_VOLUME_MOUNT_PATH` | não | — | Se um volume estiver anexado no Railway, aponte essa variável pro mount path para que `base/cache/` seja persistente entre deploys. **Sem isso, o cache de pesquisas/análises é efêmero** (perdido a cada redeploy/restart) — um warning é logado no startup nesse caso. |
| `API_TIMEOUT_SECONDS` | não | `300` | Timeout por chamada à Anthropic. |
| `API_MAX_RETRIES` | não | `3` | Tentativas com backoff exponencial em erro transitório (rate limit, 5xx, timeout). |
| `WEB_SEARCH_MAX_USES` | não | `30` | Limite de buscas web por sessão de pesquisa jurisprudencial. |

## Limitações conhecidas

- Sessões de chat vivem só em memória do processo — não sobrevivem a
  redeploy/restart e não escalam além de 1 instância.
- Sem `RAILWAY_VOLUME_MOUNT_PATH`, `base/cache/` não persiste — é só um
  registro best-effort local, não uma fonte de verdade.
