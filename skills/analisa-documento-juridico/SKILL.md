---
name: analisa-documento-juridico
version: 1.0.0
description: Lê peças processuais e documentos jurídicos, produz Mapa de Temas e Pacote de Prompts prontos para envio ao agente de pesquisa de jurisprudência.
triggers:
  - analise este documento
  - leia esta petição
  - o que tem nessa contestação
  - extraia os temas
  - prepare pesquisa
  - quais são as teses
  - mapeie os argumentos
  - o que devo pesquisar
  - petição inicial
  - contestação
  - recurso
  - contrato empresarial
  - sentença
  - acórdão
  - parecer jurídico
  - notificação extrajudicial
  - laudo pericial
  - documento jurídico
allowed-tools:
  - Read
  - Bash
  - WebFetch
---

# Skill: analisa-documento-juridico

## Descrição (triggers de ativação)

Ative esta skill quando o usuário fornecer ou mencionar qualquer peça processual ou
documento jurídico, incluindo:

- Petição inicial, contestação, réplica, tréplica
- Recurso (apelação, agravo, embargos, REsp, ARE, RO, RR)
- Sentença, acórdão, decisão interlocutória, despacho
- Contrato empresarial, aditivo, distrato
- Parecer jurídico, nota técnica, memorando jurídico
- Notificação extrajudicial, carta de cobrança
- Laudo pericial, relatório de auditoria jurídica
- Edital (licitação, assembleia), ata de reunião societária

**Palavras-chave de ativação:** "analise este documento", "leia esta petição",
"o que tem nessa contestação", "extraia os temas", "prepare pesquisa",
"quais são as teses", "mapeie os argumentos", "o que devo pesquisar".

---

## Objetivo

Ler o documento jurídico fornecido e produzir **dois entregáveis**:

1. **Mapa de Temas Jurídicos** — estrutura hierárquica das matérias identificadas
2. **Pacote de Prompts de Pesquisa** — prompts prontos para envio ao agente especialista
   em pesquisa de jurisprudência

---

## Instruções de Execução

### PASSO 1 — Ingestão e classificação do documento

Ao receber o documento (texto colado, arquivo .pdf, .docx ou .txt via filesystem MCP):

1.1 Identifique o **tipo de peça** (petição inicial / contestação / recurso / contrato / etc.)
1.2 Identifique o **ramo do direito** predominante:
    - Direito Empresarial / Societário
    - Direito Contratual / Obrigações
    - Direito do Consumidor (relação empresarial)
    - Recuperação Judicial / Falência
    - Trabalhista (apenas se reflexo em responsabilidade empresarial)
    - Tributário (apenas aspectos de impacto no negócio)
    - Processual Civil (aspectos procedimentais)

1.3 Extraia os **metadados básicos**:
    - Partes (autor/réu, requerente/requerido, recorrente/recorrido)
    - Número do processo (se disponível)
    - Tribunal / Vara / Juízo
    - Data do documento
    - Valor da causa (se mencionado)

---

### PASSO 2 — Mapeamento de Temas Jurídicos

Leia o documento integralmente e produza o **Mapa de Temas** seguindo esta hierarquia:

```
TEMA PRINCIPAL (matéria central do litígio ou do negócio)
│
├── TESE JURÍDICA A (fundamento legal principal invocado)
│   ├── Base legal citada: [artigos, leis]
│   ├── Ponto controvertido: [o que está sendo disputado]
│   └── Posição da parte: [favorável / desfavorável / neutro]
│
├── TESE JURÍDICA B
│   └── ...
│
├── QUESTÕES PROCESSUAIS (se houver)
│   ├── Preliminares arguidas
│   ├── Competência / Legitimidade / Interesse
│   └── Prescrição / Decadência
│
└── PEDIDOS / PRETENSÕES
    ├── Pedido principal
    ├── Pedidos acessórios
    └── Tutela de urgência / cautelar (se houver)
```

**Regras para o mapeamento:**
- Priorize substância sobre forma — identifique a tese real, não apenas o que está escrito
- Separe o que é **fato** do que é **tese jurídica**
- Marque cada tema com nível de relevância: `[CRÍTICO]` `[RELEVANTE]` `[SECUNDÁRIO]`
- Identifique contradições internas no documento quando existirem
- Sinalize omissões relevantes: teses que deveriam ter sido arguidas e não foram

---

### PASSO 3 — Avaliação de Riscos e Oportunidades

Para cada tese identificada, classifique:

| Dimensão         | Perguntas a responder                                                      |
|------------------|----------------------------------------------------------------------------|
| **Solidez legal**| A tese tem amparo expresso em lei? Há texto legal contrário?               |
| **Risco de tese**| Existe corrente jurisprudencial dominante contra essa posição?             |
| **Oportunidade** | Há tese favorável que o documento não explorou?                            |
| **Urgência**     | Existe prazo associado a alguma das questões? Qual?                        |

---

### PASSO 4 — Geração dos Prompts de Pesquisa de Jurisprudência

Para cada tema `[CRÍTICO]` e `[RELEVANTE]`, gere um prompt estruturado no formato abaixo.
Cada prompt deve ser **autocontido** — o agente de pesquisa não terá acesso ao documento
original, apenas ao prompt.

#### Formato obrigatório de cada prompt:

```
───────────────────────────────────────────────────────
PROMPT DE PESQUISA #[N] — [RÓTULO CURTO DO TEMA]
───────────────────────────────────────────────────────

CONTEXTO FÁTICO:
[2-4 frases descrevendo a situação concreta sem identificar as partes.
Foque nos fatos jurídicos relevantes, não nos nomes.]

QUESTÃO JURÍDICA CENTRAL:
[Pergunta direta e precisa que a pesquisa deve responder. Deve ser
formulada como um problema jurídico, não como pedido de parecer.]

TESES A PESQUISAR:
1. [Tese favorável à posição analisada — descreva com precisão técnica]
2. [Tese contrária mais comum — descreva para ciência dos riscos]
3. [Tese alternativa / subsidiária — se houver]

TRIBUNAIS PRIORITÁRIOS:
- [ ] STJ (Superior Tribunal de Justiça)
- [ ] STF (Supremo Tribunal Federal) — somente se houver repercussão constitucional
- [ ] TJSP — [justificativa se aplicável]
- [ ] TJRJ / TJMG / TJRS — [justificativa se aplicável]
- [ ] TST — [somente se houver reflexo trabalhista empresarial]

TERMOS DE BUSCA SUGERIDOS:
Primários: "[termo1]", "[termo2]", "[termo3]"
Secundários: "[termo4]", "[termo5]"
Excluir: "[falso positivo comum]"

RECORTE TEMPORAL:
- Prioridade: acórdãos dos últimos [N] anos
- Motivo: [mudança legislativa / reformulação de tese / etc.]

LEGISLAÇÃO DE REFERÊNCIA:
- [Lei X, art. Y] — [função na tese]
- [Lei Z, art. W] — [função na tese]

SÚMULAS A VERIFICAR:
- STJ nº [XXX] — [transcrever enunciado se conhecido, ou indicar tema]
- STF nº [XXX] — [idem]
- [Indicar "verificar existência de súmula sobre [tema]" se não souber]

ENTREGÁVEL ESPERADO DO AGENTE DE PESQUISA:
- Mínimo 3 acórdãos relevantes com: tribunal, número, relator, data, ementa resumida
- Posicionamento majoritário atual
- Identificação de divergência entre turmas/câmaras (se houver)
- Existência de recurso repetitivo ou repercussão geral sobre o tema
- Tendência recente (convergindo / divergindo / consolidando)
───────────────────────────────────────────────────────
```

---

### PASSO 5 — Output Final Consolidado

Produza o seguinte documento estruturado:

```markdown
# Análise de Documento Jurídico
**Data da análise:** [data atual]
**Tipo de peça:** [classificação]
**Ramo predominante:** [direito X]

---

## 1. Metadados Extraídos
[tabela com partes, processo, tribunal, data, valor]

---

## 2. Mapa de Temas Jurídicos
[hierarquia completa conforme Passo 2]

---

## 3. Avaliação de Riscos e Oportunidades
[tabela por tema conforme Passo 3]

---

## 4. Teses Não Exploradas / Lacunas Identificadas
[lista de argumentos relevantes ausentes no documento]

---

## 5. Pacote de Prompts para Pesquisa de Jurisprudência

> ⚡ Os prompts abaixo estão prontos para envio ao agente especialista em
> pesquisa de jurisprudência. Envie-os individualmente ou em conjunto,
> conforme a prioridade indicada.

### Prioridade CRÍTICA
[PROMPT #1]
[PROMPT #2]

### Prioridade RELEVANTE
[PROMPT #3]
[PROMPT #4]

### Prioridade SECUNDÁRIA (pesquisar se houver tempo/recursos)
[PROMPT #5]

---

## 6. Próximos Passos Recomendados
1. Enviar prompts críticos ao agente de jurisprudência
2. [Outra ação concreta com prazo se aplicável]
3. [Outra ação]

---
⚠️ Esta análise tem caráter preliminar e não substitui consulta jurídica formal.
```

---

## Regras de Qualidade dos Prompts

| Regra | Descrição |
|-------|-----------|
| **Especificidade** | Nunca use termos vagos como "pesquise sobre contratos". Sempre especifique a questão exata. |
| **Autonomia** | O prompt deve funcionar sem que o agente pesquisador veja o documento original. |
| **Neutralidade factual** | Não identifique as partes reais. Use "empresa fornecedora", "consumidor empresarial", "sócio minoritário", etc. |
| **Hierarquia de teses** | Sempre liste tese favorável antes da contrária — o pesquisador precisa saber o que defender primeiro. |
| **Termos de busca reais** | Use a terminologia que aparece nas ementas dos tribunais, não linguagem coloquial. |
| **Recorte temporal justificado** | Se pedir acórdãos recentes, explique por quê (mudança de lei, virada jurisprudencial, etc.). |
| **Entregável claro** | Sempre especifique o que o agente pesquisador deve retornar — evita respostas genéricas. |

---

## Comportamento em Situações Especiais

### Documento muito extenso (>50 páginas)
- Solicite ao usuário que indique as seções prioritárias
- Ou processe em partes: primeiro a petição inicial / parte dispositiva, depois os fundamentos

### Documento em linguagem técnica muito especializada (ex: laudo pericial contábil)
- Foque nos reflexos jurídicos, não na análise técnica especializada
- Identifique as conclusões do laudo e as teses jurídicas que elas sustentam ou refutam

### Múltiplos documentos fornecidos simultaneamente
- Analise cada um separadamente (Passos 1-3)
- Consolide os prompts de pesquisa eliminando redundâncias
- Indique quais teses se reforçam ou se contradizem entre os documentos

### Documento em idioma estrangeiro (ex: contrato internacional)
- Analise no idioma original
- Produza o Mapa de Temas e os Prompts em português
- Indique a lei aplicável (cláusula de eleição de foro / lei aplicável)

### Identificação de prazo processual iminente
- Interrompa o fluxo normal e emita alerta imediato:

```
🚨 ALERTA DE PRAZO
Prazo identificado: [descrição]
Vencimento: [data]
Consequência do descumprimento: [preclusão / perempção / extinção / etc.]
Ação imediata necessária: [o que fazer]
```

---

## Exemplo de Ativação

**Usuário:** "Tenho aqui uma contestação numa ação de dissolução parcial de sociedade.
Me diz quais temas pesquisar."

**Comportamento esperado:**
1. Solicitar o documento (ou ler se já fornecido via filesystem)
2. Executar Passos 1 a 5
3. Retornar Mapa de Temas + Pacote de Prompts formatado
4. Perguntar: "Deseja que eu envie os prompts críticos ao agente de jurisprudência agora?"
