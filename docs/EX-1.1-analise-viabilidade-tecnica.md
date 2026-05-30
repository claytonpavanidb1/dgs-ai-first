# Análise de Viabilidade Técnica — Assistente de Atendimento NovaTech
## Exercício 1.1 — Desenvolvedor / Trilha AI First DB1

**Data:** 2025  
**Autor:** Desenvolvedor (papel avaliado)  
**Iteração:** Este documento passou por 2 rodadas de revisão com Claude (evidenciado nas notas de iteração)

---

## 1. Estimativa do Tamanho da Base em Tokens

A regra prática usada: **1 token ≈ 0,75 palavras** (padrão para textos em português com jargão técnico).

| Fonte | Volume | Estimativa de conteúdo | Tokens estimados |
|-------|--------|----------------------|-----------------|
| PDFs SharePoint | 800 docs | 10 páginas × 400 palavras/pág = 4.000 palavras/doc | 800 × 4.000 ÷ 0,75 ≈ **4.267.000** |
| Wiki Confluence | 400 páginas | 1.500 palavras/página | 400 × 1.500 ÷ 0,75 ≈ **800.000** |
| Planilhas XLSX | 50 planilhas | ~500 células × 10 chars médios | 50 × 500 × 10 ÷ 5 ÷ 0,75 ≈ **66.000** |
| **TOTAL** | | | **~5.133.000 tokens** |

### Nota de iteração com Claude:
> *"Minha estimativa inicial era de ~3M tokens. Ao revisar com o Claude, ele apontou que: (1) PDFs com tabelas complexas têm densidade maior que documentos de texto puro; (2) os 15% de PDFs escaneados geram ruído de OCR que pode inflar o tamanho; (3) planilhas com fórmulas podem gerar texto redundante ao expandir. Revisado para ~5,1M com range realista de 5–15M dependendo da qualidade dos documentos."*

**Conclusão:** Base de ~5–15M tokens. **Não cabe em nenhuma janela de contexto atual** — isso valida a necessidade de RAG (retrieval seletivo) em vez de stuffing completo.

---

## 2. Desafios por Tipo de Fonte

### 2.1 PDFs com tabelas complexas (SharePoint — maioria dos 800 docs)

**Desafio técnico:** Parsers PDF padrão (PyPDF2, pdfminer) extraem texto de forma linear. Uma tabela de fretes com 15 colunas vira uma sequência de valores sem relação coluna-valor:

```
Sul Sudeste Centro-Oeste Nordeste Norte 1.2 1.0 1.3 1.4 1.6
```

Em vez de:
```
| Região | Multiplicador |
|--------|--------------|
| Sul    | 1.2          |
```

**Impacto no RAG:** Chunks com tabelas degradadas geram embeddings que não capturam a relação "Norte = 1.6". Resultado: perguntas sobre "multiplicador para Manaus" podem retornar chunks errados ou resposta incorreta.

**Estratégia:**
- Usar `pdfplumber` ou `camelot` para extração específica de tabelas
- Converter tabelas para Markdown antes do chunking
- Tabelas nunca são cortadas entre chunks (regra implementada no pipeline)
- Fluxogramas embutidos como imagem: extrair texto ao redor + legenda; ignorar a imagem em si na PoC

### 2.2 PDFs escaneados (~15% da base = ~120 docs)

**Desafio técnico:** Documentos escaneados são imagens. Sem OCR, o PDF parser retorna texto vazio ou caracteres ininteligíveis.

**Impacto no RAG:** 15% da base inacessível → gaps de cobertura. O assistente vai alucinir ou recusar para perguntas cobertas apenas por esses documentos.

**Estratégia:**
- Pipeline de OCR com Tesseract (open-source) ou Azure Document Intelligence (em produção)
- Incluir score de confiança do OCR nos metadados do chunk
- Chunks com confiança < 80% recebem flag "verificação humana recomendada"
- Processamento assíncrono: não bloquear ingestão de docs de boa qualidade

### 2.3 Wiki Confluence (~400 páginas com links internos e macros)

**Desafio técnico:** HTML do Confluence contém macros customizadas (`{info}`, `{warning}`, `{expand}`) que não são conteúdo legível. Links internos (`[[Procedimento de Risco]]`) criam dependências entre páginas que o chunking ignora.

**Impacto no RAG:** (1) Macros geram ruído nos chunks, poluindo o embedding. (2) Uma página que referencia outra não traz o conteúdo completo — atendente recebe resposta incompleta.

**Estratégia:**
- Usar API do Confluence para exportar em Markdown limpo (não HTML bruto)
- Resolver links internos: substituir `[[Ref]]` pelo título da página referenciada (ou pelo conteúdo se curto)
- Pré-processamento: remover macros, normalizar formatação antes do chunking

### 2.4 Planilhas XLSX (~50 arquivos com fórmulas interdependentes)

**Desafio técnico:** Fórmulas referenciam outras células e abas (`=VLOOKUP(A1,Sheet2!A:B,2,0)`). Exportar a fórmula em texto não tem significado para o LLM. Exportar valores calculados pode estar desatualizado.

**Impacto no RAG:** O assistente pode citar um valor de frete da planilha que foi atualizado manualmente sem nova ingestão.

**Estratégia:**
- Usar `openpyxl` para forçar recálculo e exportar **valores finais** (não fórmulas)
- Incluir data de exportação no metadado do chunk: `"planilha_exportada_em": "2024-01-15"`
- Implementar pipeline de re-ingestão automática quando arquivos XLSX são modificados no SharePoint

---

## 3. Análise de Orçamento de Contexto

**Modelo de referência:** GPT-4o com janela de 128K tokens

```
128.000 tokens (janela total)
─────────────────────────────────────────────────────────
  PARTES ESTÁTICAS (incluso em toda query):
  - System prompt + guardrails:           ~2.000 tokens
  ─────────────────────────────────────────────────────
  PARTES DINÂMICAS (mudam por query):
  - Metadados do cliente (tier, ID):      ~200 tokens
  - Histórico de conversa (últimas 3):    ~1.500 tokens
  - Pergunta do atendente:                ~200 tokens
  - Chunks recuperados (5–8 × ~500t):     ~3.000 tokens
  ─────────────────────────────────────────────────────
  TOTAL TÍPICO:                           ~6.900 tokens
  MARGEM DISPONÍVEL:                      ~121.100 tokens
```

**Observação crítica:** A margem de 121K tokens parece grande, mas usá-la toda seria um erro:
- **Lost in the middle:** Modelos têm atenção reduzida para informação no meio de contextos longos. Com 100+ chunks, a resposta qualidade cai drasticamente para informação posicionada no centro.
- **Custo:** 128K tokens por query × 320 chamados/dia × 60% com consulta ≈ 24,5M tokens/dia. Custo significativo.
- **Latência:** Contextos maiores aumentam o tempo de resposta.

**Conclusão de orçamento:** Usar 5–8 chunks bem selecionados por query (não lotar o contexto). O retrieval de qualidade supera a quantidade de contexto.

### Nota de iteração com Claude:
> *"Claude identificou que eu estava sendo otimista ao ignorar o histórico de conversa. Em sessions longas no Teams, o histórico acumula. Adicionei um orçamento fixo de 1.500 tokens para histórico (limitando a 3 trocas) e um mecanismo de truncamento quando excede — senão o contexto cresce indefinidamente (context rot)."*

---

## 4. Estratégia de Chunking Recomendada

**Decisão:** Chunking semântico por seção de documento, com overlap de ~50 tokens

### Justificativas:

**4.1 Tipo de pergunta do usuário**
Atendentes fazem perguntas específicas e contextuais: "Posso devolver carga perigosa?", "Qual o SLA do cliente Gold?". A resposta está numa seção específica do documento, não num trecho de 512 tokens arbitrário. Chunking por seção preserva a unidade de resposta natural.

**4.2 Lost in the middle**
Com chunks de 400–600 tokens, o retriever retorna 5–8 chunks altamente densos. O montador de prompt posiciona os mais relevantes no início e no fim do contexto — onde o modelo tem maior atenção. Chunks menores e mais numerosos aumentariam o risco de informação crítica cair no meio.

**4.3 Integridade de tabelas**
Tabelas de multiplicadores regionais e tabelas de SLA contêm toda a informação em estrutura bidimensional. Cortar uma tabela no meio cria um chunk que parece conter "Sul = 1.2, Sudeste = 1.0" mas omite as linhas seguintes. Regra implementada: tabelas são sempre mantidas inteiras em um único chunk, mesmo se excedem o tamanho médio.

**4.4 Overlap de 10% (~50 tokens)**
Garante que frases de transição entre seções não sejam perdidas. Sem overlap: "Para essas categorias, o cliente deve entrar em contato com..." (seção 3.2) começa sem o contexto de quais categorias — tornando o chunk ininteligível isoladamente.

### O que NÃO fazer:
- ❌ **Chunking fixo de 512 tokens:** Ignora estrutura do documento. Pode cortar uma tabela no meio ou partir uma lista de exceções.
- ❌ **Chunks < 200 tokens:** Muito granulares. Perdem contexto suficiente para o LLM responder com completeza.
- ❌ **Chunks > 1.000 tokens:** Prejudicam a precisão do retrieval (chunks muito grandes são similares a muitas queries diferentes), aumentam risco de lost in the middle.

---

## 5. Riscos Técnicos Identificados

| Risco | Probabilidade | Impacto | Mitigação concreta |
|-------|--------------|---------|-------------------|
| **Contradição entre versões de documentos** (PROC-042 v1 vs v2 coexistindo no SharePoint) | Alta | Alto — respostas com valores errados sem que o atendente perceba | Implementar metadado `vigente: true/false` na ingestão; boosting por data no retrieval; alerta no prompt quando versões conflitantes são recuperadas |
| **OCR de baixa qualidade em docs escaneados** | Média | Médio — 15% da base com texto degradado | Pipeline de OCR com confidence score; flag "revisar" para chunks com confiança < 80% |
| **FAQ informal como fonte primária** (sem validação de Compliance) | Alta | Médio — respostas baseadas em prática informal que pode contradizer política oficial | Metadado `doc_type: informal`; penalidade no reranking; sinalização explícita no prompt |
| **Context rot em sessões longas do Teams** | Média | Médio — respostas da 5ª+ pergunta ignoram chunks e repetem histórico | Truncamento fixo do histórico (máx 3 trocas = ~1.500 tokens); sumarização do histórico antigo |
| **Tabelas cortadas no meio do chunk** | Média | Alto — resposta com metade dos multiplicadores | Chunking com detecção de tabelas Markdown; regra: tabelas nunca são partidas |

---

## 6. Perguntas ao Tech Lead (antes de confirmar cronograma de 3 meses)

1. **"Qual o processo de governança de documentos hoje?"**
O maior risco técnico identificado é a coexistência de versões conflitantes sem marcação de vigência (PROC-042 v1 e v2). O pipeline de RAG pode mitigar isso tecnicamente, mas a solução definitiva requer que a NovaTech implemente um processo de arquivamento e versionamento. Isso está no escopo do projeto ou é pré-condição que a NovaTech precisa resolver antes do go-live?

2. **"Qual é a estratégia de atualização da base de dados do RAG?"**
A documentação é atualizada mensalmente por 3 áreas diferentes sem processo unificado. O pipeline de ingestão precisa ser acionado a cada atualização. Vamos implementar um trigger automático via SharePoint event webhook, ou a re-ingestão será manual? Uma ingestão mensal completa demora horas — precisamos de ingestão incremental para documentos críticos.

3. **"Temos acesso aos PDFs escaneados com qualidade mínima para OCR?"**
~15% da base precisará de OCR. A qualidade do OCR depende da resolução e qualidade do scan. Se os documentos foram escaneados em 150 DPI ou têm fundos coloridos, o OCR pode falhar. Precisamos de uma amostra real antes de confirmar o prazo — um mês de descoberta de qualidade real pode ser necessário antes de estimar o esforço de ingestão.

---

## Apêndice: Evidência de Iteração com Claude

**Iteração 1 — Estimativa de tokens:**
- Versão inicial: "~3M tokens baseado em média simples"
- Feedback Claude: "Documentos técnicos de logística com tabelas são mais densos que texto corrido. PDFs escaneados após OCR geram ~20% mais tokens por ruído. Planilhas com dados repetitivos podem ser mais esparsas."
- Revisão: Ajustei para 5–15M tokens com range explícito

**Iteração 2 — Orçamento de contexto:**
- Versão inicial: Não considerava crescimento do histórico de conversa
- Feedback Claude: "Em um bot integrado ao Teams, a mesma sessão pode ter 10+ perguntas. Sem limite do histórico, o contexto cresce até exceder a janela — o modelo trunca silenciosamente informação crítica."
- Revisão: Adicionei orçamento fixo para histórico (1.500 tokens = máx 3 trocas) e mecanismo de truncamento

**Iteração 3 — Chunking:**
- Versão inicial: "Chunk de 500 tokens com overlap de 50"
- Feedback Claude: "Para tabelas, tamanho fixo é insuficiente — uma tabela de 20 linhas pode ter 800 tokens. Sem exceção para tabelas, você vai cortar no meio e perder a estrutura."
- Revisão: Adicionei regra explícita: tabelas sempre inteiras, mesmo se excedem 600 tokens
