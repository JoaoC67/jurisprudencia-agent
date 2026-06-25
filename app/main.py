from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.pipeline import _req_id, load_skill, run_pesquisa, run_analise, run_analise_pdf, SKILLS_DIR
from app.settings import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("juris.main")

_REQUIRED_SKILLS = ["jurisprudencia", "analisa-documento-juridico"]
_MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.claude_api_key:
        logger.warning("CLAUDE_API_KEY não configurada — configure no Railway e faça redeploy.")
    for name in _REQUIRED_SKILLS:
        skill_path = SKILLS_DIR / name / "SKILL.md"
        if not skill_path.exists():
            logger.critical("Skill '%s' não encontrada em %s", name, skill_path)
        else:
            logger.info("Skill '%s' carregada (%d bytes)", name, skill_path.stat().st_size)
    yield


app = FastAPI(
    title="Jurisprudência Agent API",
    description="Pesquisa e análise jurisprudencial com Claude + web search",
    version="1.0.0",
    lifespan=lifespan,
)


# ── Models ────────────────────────────────────────────────────────────────────

class PesquisaRequest(BaseModel):
    prompts: Optional[List[str]] = None
    query: Optional[str] = None

    model_config = {"json_schema_extra": {
        "examples": [
            {"prompts": ["PROMPT DE PESQUISA #1 — GRUPO ECONÔMICO\n..."]},
            {"query": "Pesquise jurisprudência do STJ sobre supressio em representação comercial"},
        ]
    }}


class AnaliseTextoRequest(BaseModel):
    texto: str


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "model": settings.claude_model}


@app.post("/pesquisar")
async def pesquisar(req: PesquisaRequest):
    """
    Pesquisa jurisprudência para um ou mais prompts estruturados.

    Aceita:
    - `prompts`: lista de prompts estruturados (formato do skill /analisa-documento-juridico)
    - `query`: pergunta em linguagem livre (alternativa a prompts)
    """
    if not settings.claude_api_key:
        raise HTTPException(status_code=503, detail="CLAUDE_API_KEY não configurada no servidor.")

    rid = str(uuid.uuid4())[:8]
    _req_id.set(rid)

    prompts: list[str] = []
    if req.prompts:
        prompts = [p.strip() for p in req.prompts if p.strip()]
    elif req.query:
        prompts = [req.query.strip()]

    if not prompts:
        raise HTTPException(status_code=422, detail="Forneça 'prompts' (lista) ou 'query' (string).")

    if len(prompts) > 10:
        raise HTTPException(status_code=422, detail="Máximo 10 prompts por requisição.")

    try:
        relatorio, usage = await run_pesquisa(prompts)
    except Exception as exc:
        logger.exception("[%s] Erro na pesquisa jurisprudencial", rid)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return JSONResponse({
        "relatorio": relatorio,
        "prompts_executados": len(prompts),
        "tokens": usage,
        "req_id": rid,
    })


@app.post("/analisar/texto")
async def analisar_texto(req: AnaliseTextoRequest):
    """Analisa documento jurídico em formato texto e retorna mapa de temas + prompts de pesquisa."""
    if not settings.claude_api_key:
        raise HTTPException(status_code=503, detail="CLAUDE_API_KEY não configurada no servidor.")

    rid = str(uuid.uuid4())[:8]
    _req_id.set(rid)

    if not req.texto.strip():
        raise HTTPException(status_code=422, detail="'texto' não pode ser vazio.")

    if len(req.texto) > 500_000:
        raise HTTPException(status_code=422, detail="Documento excede 500.000 caracteres.")

    try:
        analise, usage = await run_analise(req.texto)
    except Exception as exc:
        logger.exception("[%s] Erro na análise de documento texto", rid)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return JSONResponse({"analise": analise, "tokens": usage, "req_id": rid})


@app.post("/analisar/pdf")
async def analisar_pdf(file: UploadFile = File(...)):
    """Analisa documento jurídico em PDF e retorna mapa de temas + prompts de pesquisa."""
    if not settings.claude_api_key:
        raise HTTPException(status_code=503, detail="CLAUDE_API_KEY não configurada no servidor.")

    rid = str(uuid.uuid4())[:8]
    _req_id.set(rid)

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type != "application/pdf":
        raise HTTPException(status_code=415, detail=f"Tipo não suportado: {content_type!r}. Use application/pdf.")

    file_bytes = await file.read()
    if len(file_bytes) > _MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail=f"PDF excede limite de {_MAX_PDF_BYTES // (1024*1024)} MB.")
    if not file_bytes:
        raise HTTPException(status_code=422, detail="Arquivo PDF vazio.")

    try:
        analise, usage = await run_analise_pdf(file_bytes)
    except Exception as exc:
        logger.exception("[%s] Erro na análise de PDF", rid)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return JSONResponse({"analise": analise, "tokens": usage, "req_id": rid})
