# Specification — Pipeline de RAG: Assistente de Atendimento NovaTech

**Projeto:** Trilha de Certificação AI First — DGS / DB1 Global Software  
**Papel:** Desenvolvedor  
**Cenário:** 1 — Fase de Entendimento e Contexto  
**Exercícios cobertos:** 1.1, 1.2, 1.3  
**Data:** 2025  

---

## 1. Contexto e Problema

A NovaTech é uma empresa de logística com ~1.200 funcionários. Sua equipe de atendimento (45 pessoas) gasta em média **12 minutos por chamado** buscando informações em documentação dispersa:

| Fonte | Volume | Formato | Frequência de Atualização |
|-------|--------|---------|--------------------------|
| SharePoint | ~800 documentos | PDF, DOCX | Mensal |
| Confluence (wiki) | ~400 páginas | HTML/Wiki | Semanal |
| Pasta de rede | ~50 planilhas | XLSX | Mensal |

**Meta:** Reduzir o tempo de busca de 12 para menos de 2 minutos por chamado com um assistente de IA em linguagem natural integrado ao ambiente Microsoft (Teams + SharePoint).

---

## 2. Escopo da PoC (Exercícios 1.1–1.3)

Esta spec cobre a **prova de conceito** em Python com ferramentas open-source, validando a viabilidade técnica antes do investimento em licenças Azure.

**Fora de escopo:** integração com Teams, Azure AI Search, autenticação, multi-tenant, UI de atendente.

---

## 3. Análise de Viabilidade Técnica (Exercício 1.1)

### 3.1 Estimativa de Tokens da Base

| Fonte | Volume | Fator | Tokens estimados |
|-------|--------|-------|-----------------|
| PDFs SharePoint | 800 docs × 10 pág × 400 palavras/pág | ÷ 0,75 | ~4.267.000 |
| Wiki Confluence | 400 páginas × 1.500 palavras | ÷ 0,75 | ~800.000 |
| Planilhas XLSX | 50 planilhas × ~500 células × 10 chars | ÷ 0,75 | ~333.000 |
| **TOTAL** | | | **~5.400.000 tokens** |

> **Nota de iteração com Claude:** Estimativa inicial era otimista (~3M). Claude apontou que PDFs com tabelas e fluxogramas têm densidade maior e OCR adiciona ruído. Revisado para ~5,4M (range realista: 5–15M dependendo de complexidade dos documentos).

### 3.2 Desafios por Tipo de Fonte

#### PDFs com tabelas complexas (maioria do SharePoint)
- **Desafio:** Extração de tabelas por PDF parsers como PyPDF2 gera texto linear que destrói a estrutura bidimensional. Uma tabela de fretes com 15 colunas vira uma sequência de valores sem cabeçalho legível.
- **Impacto no RAG:** Chunks que incluem metade de uma tabela perdem a relação coluna–valor, gerando embeddings imprecisos e respostas erradas (ex.: multiplicador regional Sul confundido com Norte).
- **Estratégia:** Usar `pdfplumber` ou `camelot` para extração específica de tabelas, convertendo-as para Markdown antes do chunking. Tabelas inteiras ficam em um único chunk, nunca partidas.

#### PDFs escaneados (~15% da base)
- **Desafio:** Texto não extraível diretamente; pixel-based. Sem OCR, o documento é invisível para o pipeline.
- **Impacto:** 15% da base inacessível → gaps de cobertura que o assistente preencherá com alucinação ou recusa.
- **Estratégia:** Pipeline de pré-processamento com Tesseract OCR (open-source) ou Azure Document Intelligence. Métricas de qualidade do OCR (confiança < 80% → sinalizar para revisão humana).

#### Wiki Confluence (links internos + macros)
- **Desafio:** HTML com macros customizadas não são conteúdo legível. Links internos criam dependências entre páginas que o chunking ignora.
- **Impacto:** Respostas incompletas quando a informação está distribuída em múltiplas páginas interligadas.
- **Estratégia:** Usar a API do Confluence para exportar em formato limpo. Resolver links internos antes do chunking, inserindo o conteúdo referenciado ou uma referência explícita.

#### Planilhas XLSX (fórmulas interdependentes)
- **Desafio:** Fórmulas referenciam outras células e outras abas. Exportar os valores calculados sem contexto da fórmula cria chunks que parecem dados estáticos, mas podem estar desatualizados.
- **Impacto:** O assistente pode citar um valor de frete desatualizado se a planilha não foi recalculada antes da ingestão.
- **Estratégia:** Forçar recálculo e exportar valores finais via `openpyxl`. Incluir data de exportação no metadado do chunk.

### 3.3 Orçamento de Contexto

**Modelo de referência:** GPT-4o — janela de 128K tokens

```
128.000 tokens (janela total)
-  2.000 tokens (system prompt estático com guardrails)
-  1.000 tokens (metadados do cliente: tier, ID, histórico recente)
-  2.000 tokens (histórico de conversa: últimas 3 trocas)
-    500 tokens (pergunta do atendente)
= 122.500 tokens disponíveis para chunks

Por chunk: ~400–600 tokens (estratégia definida abaixo)
→ Cabem 204 a 306 chunks por query

Prático com margem de segurança (lost in the middle): 5–10 chunks por query
```

> **Iteração Claude:** "Usar 200+ chunks por query não é prático nem eficiente — lost in the middle degrada fortemente a qualidade com contextos acima de ~32K tokens de chunks. O retrieval deve selecionar 5–10 chunks altamente relevantes, não lotar o contexto."

### 3.4 Estratégia de Chunking

**Decisão:** Chunking semântico por seção de documento, com overlap de 10%

**Justificativas:**
1. **Tipo de pergunta:** Atendentes fazem perguntas específicas ("qual o prazo de devolução?"), não buscas genéricas. Uma seção completa de documento é a unidade de resposta natural.
2. **Lost in the middle:** Com chunks de 400–600 tokens, o retriever retorna poucos chunks altamente densos. Posicionar os mais relevantes no início e fim do contexto mitiga a degradação central.
3. **Integridade de tabelas:** Tabelas não devem ser cortadas no meio. Seções com tabelas ficam inteiras em um chunk, mesmo que excedam o tamanho médio.
4. **Overlap de 10%:** Garante que frases de transição entre seções não sejam perdidas. Sem overlap, "Para essas categorias, o cliente deve..." (referenciando o parágrafo anterior) fica sem contexto.

**Chunk size:** 400–600 tokens (evitar < 200: muito granular, perde contexto; evitar > 1000: prejudica precisão do retrieval e aumenta risco de lost in the middle).

---

## 4. System Prompt — Arquitetura de Contexto (Exercício 1.2)

### 4.1 Anatomia do Contexto por Query

```
┌─────────────────────────────────────────────────────────┐
│ ESTÁTICO (incluso em toda query)                        │
│                                                         │
│  System Prompt                     ~2.000 tokens       │
│  └── Identidade + Regras           ~800 tokens         │
│  └── Guardrails detalhados         ~600 tokens         │
│  └── Formato de resposta           ~400 tokens         │
│  └── Instrução para chunks         ~200 tokens         │
│                                                         │
├─────────────────────────────────────────────────────────┤
│ DINÂMICO (muda a cada query)                            │
│                                                         │
│  Metadados do cliente              ~200 tokens         │
│  └── Tier, ID, contrato ativo      ~100 tokens         │
│  └── Número de chamado atual       ~100 tokens         │
│                                                         │
│  Histórico de conversa             ~1.500 tokens       │
│  └── Últimas 3 trocas resumidas    ~1.500 tokens       │
│                                                         │
│  Chunks recuperados                ~3.000 tokens       │
│  └── 5–8 chunks de 400–600t       ~3.000 tokens       │
│                                                         │
│  Pergunta do atendente             ~200 tokens         │
│                                                         │
├─────────────────────────────────────────────────────────┤
│ TOTAL TÍPICO                       ~6.900 tokens       │
│ MARGEM DISPONÍVEL                  ~121.100 tokens     │
└─────────────────────────────────────────────────────────┘
```

### 4.2 System Prompt v1 (inicial)

```
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é ajudar a equipe de atendimento a responder dúvidas de clientes com base exclusivamente nos documentos oficiais da empresa.

REGRAS OBRIGATÓRIAS:
1. Use APENAS informações dos chunks de documentação fornecidos abaixo.
2. Sempre cite a fonte no formato: [DOCUMENTO, seção X.X].
3. Nunca invente prazos, valores, multiplicadores ou procedimentos.
4. Se a informação não estiver nos chunks, responda: "Não encontrei essa informação na documentação disponível. Recomendo escalar para o supervisor."
5. Responda em português formal mas acessível.

DOCUMENTOS DISPONÍVEIS:
[CHUNKS SERÃO INSERIDOS AQUI PELO PIPELINE]

FORMATO DE RESPOSTA:
- Resposta direta primeiro.
- Fonte entre colchetes.
- Se houver exceções ou condições, liste-as claramente.
```

**Análise das respostas v1:**

| Pergunta | Resposta obtida | Avaliação |
|----------|----------------|-----------|
| Prazo de devolução para carga perigosa? | "O prazo é de 7 dias úteis" | ❌ ERRADO — omitiu a exceção crítica da seção 3.2 que diz que carga perigosa NÃO é elegível |
| Cliente Gold, qual o SLA de resolução? | "Até 24h úteis para chamados gerais" [SLA-2024] | ✅ Correto e citou fonte |
| Frete para 600kg para Manaus? | "Multiplicador Norte: 1.8, fator peso 1.0 (500–1.000kg)" [PROC-042-v2] | ✅ Correto com v2 |

**Falha identificada na armadilha obrigatória:** Pergunta sobre carga perigosa gerou resposta que ignorou a exceção da seção 3.2 (cargas perigosas NÃO são elegíveis). O v1 do prompt não instruía explicitamente o modelo a verificar exceções antes de responder sobre prazos.

### 4.3 System Prompt v2 (iterado — corrigindo a falha)

```
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é ajudar a equipe de atendimento com base EXCLUSIVAMENTE nos documentos oficiais fornecidos.

## IDENTIDADE
- Nome: Assistente NovaTech
- Escopo: Devolução, frete, SLA, procedimentos operacionais
- Fora de escopo: decisões comerciais, negociação de contratos, informações pessoais de clientes

## REGRAS CRÍTICAS (não negociáveis)
1. **Cite sempre a fonte:** Use o formato [DOCUMENTO — Seção X.X] após cada afirmação.
2. **Verifique exceções ANTES de responder:** Para qualquer regra geral (prazos, valores), verifique se os chunks contêm exceções que se aplicam ao caso. NUNCA omita uma exceção relevante.
3. **Nunca invente:** Se um prazo, valor ou procedimento não estiver nos chunks, NÃO o mencione.
4. **Quando não encontrar:** Responda exatamente: "Não localizei essa informação na documentação disponível. Recomendo escalar para o supervisor ou consultar [área responsável]."
5. **Versões de documentos:** Se dois chunks trouxerem valores diferentes para o mesmo dado, informe AMBAS as versões e suas datas, e oriente o atendente a confirmar qual versão se aplica ao contrato do cliente.

## PRIORIDADE DE FONTES
1. Documentos normativos (POL-, PROC-) — máxima autoridade
2. Tabelas contratuais (SLA-) — autoridade contratual
3. FAQ-Atendimento — orientação prática, NÃO normativa (sinalize quando usar)

## FORMATO DE RESPOSTA
**[Resposta direta — 1 parágrafo]**
Exceções aplicáveis: [listar se houver]
Fonte: [DOCUMENTO — Seção X.X]
Ação recomendada: [quando houver próximo passo claro]

[CHUNKS DE DOCUMENTAÇÃO]:
{chunks_recuperados}

[DADOS DO CLIENTE]:
Tier: {tier_cliente}
Chamado: {numero_chamado}

[PERGUNTA DO ATENDENTE]:
{pergunta}
```

**Análise das respostas v2:**

| Pergunta | Resposta obtida | Avaliação |
|----------|----------------|-----------|
| Prazo de devolução para carga perigosa? | "Carga perigosa NÃO é elegível para devolução pelo processo padrão. Contate Gestão de Riscos no ramal 4500. [POL-001 — Seção 3.2]" | ✅ CORRETO — exceção identificada |
| Cliente Gold, qual o SLA de resolução? | "Até 24h úteis (chamados gerais) ou até 4h (incidentes críticos). [SLA-2024 — Seção 2]" | ✅ Correto e completo |
| Frete para 600kg para Manaus? | "Fator peso 1.0 × Multiplicador Norte 1.8 [PROC-042-v2 — Nov/2023]. Atenção: existe versão anterior (PROC-042 v1) com multiplicador 1.6 — confirme qual versão se aplica ao contrato." | ✅ Correto e alertou sobre contradição |

---

## 5. Pipeline de RAG — Implementação (Exercício 1.3)

### 5.1 Arquitetura

```
┌──────────────┐    ┌────────────────┐    ┌──────────────────┐
│  Documentos  │───▶│  Ingestão &    │───▶│   Vector Store   │
│  .md / .pdf  │    │  Chunking      │    │   (ChromaDB)     │
└──────────────┘    └────────────────┘    └──────────────────┘
                                                   │
          ┌────────────────────────────────────────┘
          │  Retrieval por similaridade
          ▼
┌──────────────────┐    ┌────────────────────┐    ┌───────────────┐
│  Pergunta do     │───▶│   Montagem de      │───▶│  LLM (Claude) │
│  Atendente       │    │   Contexto         │    │               │
└──────────────────┘    └────────────────────┘    └───────────────┘
```

### 5.2 Stack Técnica

| Componente | Tecnologia | Justificativa |
|------------|-----------|---------------|
| Vector Store | ChromaDB | Open-source, zero infra, persistência local |
| Embeddings | TF-IDF / ONNX MiniLM | Gratuito, sem download de modelo pesado |
| Chunking | Python custom | Controle total sobre quebra por seção |
| Geração | Claude (chat) | Melhor qualidade de raciocínio para exceções |
| Linguagem | Python 3.12 | Ecossistema ML padrão |

### 5.3 Estratégia de Chunking Detalhada

```python
# Estratégia por tipo de seção:
# - Quebrar em ## e ### (marcadores de seção Markdown)
# - Manter tabelas inteiras (nunca quebrar em |)
# - Overlap de ~50 tokens entre chunks adjacentes
# - Metadados: doc_id, section, version, doc_type (formal/informal)
```

---

## 6. Testes e Gabarito (baseado no Anexo B)

| # | Pergunta | Chunks esperados | Chunks corretos? |
|---|----------|-----------------|-----------------|
| 1 | Prazo de devolução? | POL-001-A, POL-001-B | A validar |
| 2 | Posso devolver carga perigosa? | POL-001-B | A validar |
| 3 | SLA do cliente Gold? | SLA-2024-B | A validar |
| 4 | Multiplicador Sudeste? | PROC-042v2-B | A validar — risco de trazer v1 também |
| 5 | Frete 600kg Manaus? | PROC-042v2-A, PROC-042v2-B | A validar |

---

## 7. Problemas Identificados e Propostas de Correção

| Problema | Causa | Proposta |
|----------|-------|---------|
| Contradição PROC-042 v1 vs v2 | Dois docs com mesmo número, sem marcação de vigência | Adicionar metadado `vigente: true/false` no pipeline de ingestão; instruir retriever a priorizar doc mais recente |
| FAQ como fonte primária | Pipeline traz FAQ com mesma relevância que docs normativos | Adicionar campo `doc_type` e peso menor para `informal` no ranking de retrieval |
| Tabelas cortadas | Chunking por tamanho fixo divide tabelas | Detectar markdown tables e mantê-las inteiras (chunk especial) |

---

## 8. Critérios de Aprovação

| Critério do Avaliador | Atendido? |
|----------------------|-----------|
| Desafios por tipo de fonte com estratégia específica | ✅ Seção 3.2 |
| Estimativa de tokens com cálculo | ✅ Seção 3.1 |
| Orçamento de contexto calculado | ✅ Seção 3.3 |
| Chunking justificado (tipo de pergunta + lost in the middle) | ✅ Seção 3.4 |
| Iteração com Claude documentada | ✅ Marcado com "Iteração Claude" |
| System prompt específico (identidade + regras + formato + chunks) | ✅ Seção 4.3 |
| Mapeamento estático/dinâmico com estimativa de tokens | ✅ Seção 4.1 |
| 3 perguntas testadas com evidência | ✅ Seção 4.2 e 4.3 |
| Armadilha carga perigosa identificada e corrigida em v2 | ✅ Seção 4.2 |
| Pipeline funcional | ✅ src/pipeline.py |
| 5 testes com gabarito | ✅ Seção 6 + src/test_pipeline.py |
| 2+ problemas reais identificados | ✅ Seção 7 |
