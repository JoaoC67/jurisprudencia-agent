---
name: jurisprudencia
version: 2.0.0
description: Pesquisar, verificar e sintetizar jurisprudência brasileira relevante sobre um tema jurídico dado. Output é relatório estruturado com julgados verificados, organizados por tese jurídica, pronto para uso em petições, pareceres e contratos.
triggers:
  - pesquise jurisprudência
  - levante julgados
  - busque julgados
  - busque jurisprudência
  - encontre precedentes
  - pesquisa jurisprudencial
  - jurisprudência sobre
  - precedentes sobre
  - teses jurídicas
  - pesquise sobre
  - consultar jurisprudência
  - busque acórdãos sobre
  - pesquisar acórdãos
  - enviar prompts ao agente de jurisprudência
allowed-tools:
  - WebSearch
  - WebFetch
  - Read
  - Write
  - Bash
---

# Skill: jurisprudencia

## Propósito

Pesquisar, verificar e sintetizar jurisprudência brasileira relevante sobre um tema jurídico dado.
O output é um relatório estruturado com julgados verificados, organizados por tese jurídica,
pronto para uso em petições, pareceres e contratos.

Esta skill é **bloqueante**: nenhuma peça processual ou parecer pode ser entregue sem que
esta skill tenha sido executada primeiro.

---

## Ativação

Esta skill é acionada quando a demanda contém qualquer um dos seguintes elementos:

- Pedido explícito de pesquisa de jurisprudência, precedentes ou teses
- Verbo de ação: *"pesquise"*, *"levante"*, *"busque julgados"*, *"encontre precedentes"*
- Menção a instituto jurídico que requeira suporte jurisprudencial (ex: desconsideração
  da personalidade jurídica, responsabilidade civil, dissolução irregular etc.)
- Chamada interna de outra skill (ex: `peticao` solicita suporte jurisprudencial)

---

## Ferramentas Permitidas

| Ferramenta | Uso permitido |
|---|---|
| `WebSearch` | Busca inicial por tese, número de processo, ementa |
| `WebFetch` | Verificação e extração de ementa completa nas fontes oficiais |
| `Read` | Leitura de base interna (pasta `base/`) para jurisprudência já catalogada |
| `Write` | Salvar resultado em `base/cache/` para reuso |
| `Bash` | Apenas para parsing local de arquivos PDF baixados |

**Não é permitido** nesta skill: criar documentos .docx, acionar `schedule`, ou
executar qualquer ação de escrita em sistemas externos.

---

## Hierarquia de Fontes

Execute a pesquisa respeitando rigorosamente esta ordem de prioridade.
Só avance para o nível seguinte se o anterior não produzir resultados suficientes.

```
Nível 1 — Vinculante / Alta autoridade
  ├── STF  (Supremo Tribunal Federal)          → stf.jus.br
  └── STJ  (Superior Tribunal de Justiça)      → stj.jus.br

Nível 2 — Federal especializado
  ├── TST  (Tribunal Superior do Trabalho)     → tst.jus.br
  └── TRF  (Tribunais Regionais Federais 1-6)  → trf*.jus.br

Nível 3 — Estadual (usar quando precedente federal ausente ou insuficiente)
  ├── TJSP (São Paulo)                         → tjsp.jus.br
  ├── TJRJ (Rio de Janeiro)                    → tjrj.jus.br
  ├── TJMG (Minas Gerais)                      → tjmg.jus.br
  ├── TJMS (Mato Grosso do Sul)                → tjms.jus.br  ← prioritário para casos em MS
  └── outros TJs conforme jurisdição do caso

Nível 4 — Agregadores (validação cruzada, não como fonte primária)
  ├── JusBrasil                                → jusbrasil.com.br
  └── Migalhas / CONJUR                        → apenas para referência de tese
```

> **Regra de ouro:** A citação final deve sempre apontar para a fonte primária
> (portal do tribunal), nunca para JusBrasil ou agregadores.

---

## Protocolo de Execução

### Passo 0 — Verificar cache

Antes de iniciar qualquer pesquisa, verifique se existe cache válido (menos de 30 dias)
em `base/cache/` para o mesmo tema. Se existir, retorne o cache ao invés de repetir a pesquisa.

> **Nota (execução via API/serviço hospedado):** quando esta skill roda através do
> `jurisprudencia-agent` (FastAPI), o Passo 0 é executado automaticamente pelo serviço
> **antes** de te acionar — o modelo não recebe `Read`/`Write` nessa via, então não há
> como fazer essa checagem dentro da conversa. Se você está recebendo este prompt, é
> porque o serviço já verificou e não havia cache válido; não é preciso (nem possível)
> repetir a checagem aqui. `Read`/`Write`/`Bash` continuam válidos apenas quando esta
> skill roda interativamente (ex: Claude Code com filesystem local).

```
base/
└── cache/
    ├── desconsideracao-personalidade-juridica-2025-06-01.md
    ├── responsabilidade-civil-medica-2025-05-15.md
    └── ...
```

### Passo 1 — Recebimento e análise da demanda

Ao receber a solicitação, extraia:
- **Tema central** (ex: "responsabilidade do sócio por dívida tributária")
- **Ramo do direito** (empresarial, civil, trabalhista, tributário, regulatório)
- **Jurisdição relevante** (federal, estadual, qual estado)
- **Recorte temporal** solicitado (padrão: últimos 5 anos; se não informado, aplicar padrão)
- **Finalidade** (petição / contrato / parecer / consulta interna)

O usuário pode fornecer:
- Prompt estruturado (gerado pelo skill `/analisa-documento-juridico`)
- Pergunta em linguagem livre ("pesquise sobre X")
- Lista de temas para pesquisar

### Passo 2 — Construção das queries de busca

Monte ao menos **3 queries distintas** por tese, variando termos técnicos e sinônimos.

Exemplos para "desconsideração da personalidade jurídica":
```
"desconsideração da personalidade jurídica" "sócio" STJ
"disregard of legal entity" OR "desconsideração inversa" STJ empresarial
"abuso de direito" "confusão patrimonial" art. 50 Código Civil STJ 2022 2023 2024
```

Inclua sempre:
- Número do artigo de lei quando aplicável (ex: `art. 50 CC`, `art. 133 CTN`)
- Ano(s) de interesse
- Tribunal alvo

### Passo 3 — Busca e coleta

Para cada query:
1. Execute `WebSearch` e colete os 5 primeiros resultados relevantes.
2. **Tente o site oficial primeiro** (WebFetch na URL de pesquisa do tribunal).
3. **Fallback: JusBrasil** — use WebSearch com: `site:jusbrasil.com.br [tribunal] [termos primários]`
4. Para cada resultado promissor, execute `WebFetch` na URL do tribunal para extrair:
   - Número completo do processo (ex: REsp 1.234.567/SP)
   - Órgão julgador (ex: 3ª Turma do STJ)
   - Relator(a)
   - Data do julgamento
   - Ementa completa (copiar literalmente, sem parafrasear)
   - Dispositivo / tese fixada (se recurso repetitivo ou súmula)
5. Descarte resultados onde não for possível confirmar ementa na fonte primária.

### Passo 4 — Verificação de autenticidade

Para **cada julgado** a ser incluído no output:

- [ ] Acessei a URL do portal oficial do tribunal?
- [ ] Confirmei o número do processo na página oficial?
- [ ] A ementa transcrita é cópia fiel do original (sem paráfrase)?
- [ ] O relator e a data conferem com os metadados da página?

Se qualquer item falhar → **descartar o julgado** e registrar como "não verificado".

### Passo 5 — Classificação e síntese

Agrupe os julgados verificados por **tese jurídica** (não por tribunal):

```
Tese A: [enunciado da tese]
  - Julgados que sustentam a tese: [lista]
  - Julgados contrários ou com ressalvas: [lista]
  - Tendência atual: [convergente / divergente / em evolução]

Tese B: [enunciado da tese]
  ...
```

Identifique se há:
- **Recurso repetitivo** (STJ) ou **repercussão geral** (STF) sobre o tema → priorizar
- **Súmula** aplicável → listar com número e enunciado completo
- **Tese firmada em IAC ou IRDR** nos TJs → mencionar

Classifique a tendência:
- **Consolidando** — entendimento uniforme, sem divergências relevantes
- **Convergindo** — maioria caminha para uma direção, mas ainda há dissenso
- **Divergindo** — entendimentos opostos relevantes entre turmas/tribunais
- **Em revisão** — tese sendo reexaminada (afetação a repetitivo, pedido de superação etc.)

### Passo 6 — Output

Produza o relatório no formato definido abaixo e entregue ao solicitante
(usuário ou skill chamadora).

Após entregar, salve o resultado em `base/cache/[tema-slug]-[AAAA-MM-DD].md`.

---

## Formato de Output

```markdown
# Relatório de Jurisprudência — [Tema]

**Elaborado em:** [data]
**Finalidade:** [petição / parecer / consulta]
**Recorte temporal:** [período pesquisado]
**Fontes consultadas:** [lista de portais acessados]

---

## Síntese Executiva

[2-4 parágrafos resumindo o estado atual da jurisprudência sobre o tema,
a tendência predominante e eventuais divergências relevantes. Linguagem
técnica, sem reprodução literal de ementas aqui.]

---

## Súmulas e Teses Vinculantes

[Se houver — listar com número, enunciado e tribunal. Se não houver, omitir seção.]

---

## Julgados por Tese

### Tese 1: [Enunciado]

**Tendência:** [convergente / divergente / em evolução]

#### [Tribunal] — [Número do processo]
- **Órgão:** [Turma/Câmara]
- **Relator(a):** [Nome]
- **Data:** [DD/MM/AAAA]
- **Ementa:**
  > [Transcrição literal da ementa, entre aspas ou em bloco de citação]
- **Relevância para o caso:** [1-2 frases explicando por que este julgado é pertinente]

[repetir para cada julgado desta tese]

---

### Tese 2: [Enunciado]
[...]

---

## Julgados Não Confirmados

[Lista de julgados encontrados mas não verificados na fonte primária,
com motivo da exclusão. Preservar para auditabilidade.]

---

## Referências (ABNT)

BRASIL. Superior Tribunal de Justiça. [Tipo de acórdão] n. [número].
[Turma/Seção]. Relator(a): [Nome]. Brasília, [data]. Disponível em:
[URL]. Acesso em: [data de acesso].

[repetir para cada julgado incluído]

---

*Este relatório tem caráter informativo e não substitui a análise do
advogado responsável pelo caso concreto.*
```

---

## Critérios de Qualidade

A skill só deve encerrar e entregar o output se todos os critérios abaixo forem atendidos:

| Critério | Mínimo aceitável |
|---|---|
| Julgados verificados na fonte primária | 100% dos incluídos |
| Tribunais superiores consultados | STF e STJ sempre |
| Queries distintas executadas | Mínimo 3 |
| Julgados por tese (quando tese existe) | Mínimo 2 por tese |
| Recorte temporal coberto | Conforme solicitado; padrão: 5 anos |
| Súmulas verificadas | Sim, quando existentes |
| Seção de "Julgados Não Confirmados" | Sempre presente (pode estar vazia) |

Se o tema for muito específico e não houver jurisprudência suficiente, declare
expressamente no relatório e aponte teses análogas ou doutrina pertinente.

---

## Casos Especiais

### Tema sem jurisprudência direta
Declare: *"Não foram localizados precedentes específicos sobre [tema] nas fontes
pesquisadas no período [X a Y]."* Em seguida, busque:
1. Teses análogas (mesmo instituto jurídico, contexto diferente)
2. Doutrina majoritária (mencionar autores e obras, sem inventar citações)
3. Normas e regulamentos aplicáveis

### Divergência jurisprudencial
Se STJ e TJs divergirem:
- Priorize o entendimento do STJ
- Registre a divergência com os julgados de ambos os lados
- Aponte se há recurso repetitivo pendente sobre o tema

### Resultado desfavorável à tese
- Nunca omitir o resultado desfavorável
- Apresentar os dois lados
- Acrescentar seção: **⚠️ Atenção estratégica:** [implicação para a tese]

### Julgados muito antigos (mais de 10 anos)
- Incluir apenas se: (a) não há precedente mais recente, ou (b) o julgado
  é fundante da tese e segue sendo citado pela corte
- Sinalizar com nota: *"Julgado anterior a 10 anos — verificar se mantido
  o entendimento em precedentes mais recentes."*

### Súmula encontrada
- Transcrever o enunciado completo
- Informar o número e o tribunal
- Verificar se foi cancelada ou modificada

### Matéria em evolução legislativa
Se o tema envolver lei recentemente alterada (ex: Reforma do CPC, LGPD,
nova Lei das Falências):
- Verificar se o julgado é anterior ou posterior à alteração
- Sinalizar: *"Julgado anterior à [Lei X/AAAA] — aplicabilidade deve ser
  avaliada à luz da nova redação."*

---

## Integração com outras skills

- **`/analisa-documento-juridico`** → gera prompts estruturados que esta skill consome
- **`/peticao`** (futura) → chama esta skill como pré-requisito antes de redigir a peça

Quando ativado via chamada interna, retornar output estruturado para a skill chamadora,
não diretamente ao usuário.
