"""
Configura o ambiente ANTES de qualquer `import app...` acontecer em outros
módulos de teste. pydantic-settings dá prioridade a variáveis de ambiente do
processo sobre o .env, então isso garante que os testes nunca dependem (nem
arriscam usar sem querer) a CLAUDE_API_KEY real do .env local.
"""
import os

os.environ.setdefault("CLAUDE_API_KEY", "test-key-not-real")
os.environ.setdefault("AGENT_API_KEY", "")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ.setdefault("CLAUDE_MODEL", "claude-sonnet-4-6")
