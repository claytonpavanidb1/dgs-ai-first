# Exercício 1.2 — Prototipação de Prompt com Engenharia de Contexto
## Desenvolvedor / Trilha AI First DB1 — NovaTech

---

## 1. Mapeamento Estático vs Dinâmico do Contexto

A engenharia de contexto exige distinguir o que muda a cada query do que permanece fixo.

### Anatomia completa de uma query (por tipo de parte):

```
┌─────────────────────────────────────────────────────────────┐
│ ESTÁTICO — incluso em toda query, raramente muda            │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  System Prompt                           ~2.000 tokens     │
│  ├── Identidade do assistente            ~200 tokens        │
│  ├── Regras críticas e guardrails        ~600 tokens        │
│  ├── Prioridade de fontes                ~200 tokens        │
│  ├── Formato de resposta esperado        ~400 tokens        │
│  └── Instrução de uso dos chunks         ~600 tokens        │
│                                                             │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│ DINÂMICO — muda a cada query                                │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Metadados do cliente           ~200 tokens (por query)    │
│  ├── Tier (Gold/Silver/Standard)         ~50 tokens         │
│  ├── ID do chamado atual                 ~50 tokens         │
│  └── Número do contrato                  ~100 tokens        │
│                                                             │
│  Histórico de conversa          ~0–1.500 tokens (crescente)│
│  └── Últimas 3 trocas resumidas          ~1.500 tokens      │
│      (truncado após 3 para evitar context rot)             │
│                                                             │
│  Chunks recuperados             ~2.000–4.000 tokens        │
│  └── 5–8 chunks × 400–600 tokens                           │
│      (selecionados por similaridade semântica)             │
│                                                             │
│  Pergunta do atendente          ~50–500 tokens             │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  TOTAL TÍPICO                   ~4.900–8.200 tokens        │
│  MARGEM DISPONÍVEL (GPT-4o)     ~119.800–123.100 tokens    │
└─────────────────────────────────────────────────────────────┘
```

**Por que essa distinção importa para a engenharia:**
- Partes estáticas → armazenar em memória, enviar como `system` role na API
- Partes dinâmicas → montar a cada request, com controle de orçamento por tipo
- Se o orçamento de chunks (4.000 tokens) for estourado: truncar o **histórico** primeiro, depois reduzir chunks, nunca cortar o system prompt

---

## 2. System Prompt v1 (versão inicial)

```
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Responda perguntas sobre procedimentos, SLAs e regras de frete.
Use apenas as informações dos documentos fornecidos.
Cite a fonte. Se não souber, diga que não sabe.
```

**Estimativa v1:** ~60 tokens. Problema: extremamente genérico.

---

## 3. Testes com v1 — Resultados e Análise

Testado com os 3 chunks simulados do exercício + pergunta:

### Teste 1: "Qual o prazo de devolução para carga perigosa?"

**Chunks fornecidos ao Claude:**
- Chunk A (POL-001, seção 3.2): inclui o prazo geral de 7 dias E a exceção para cargas perigosas

**Resposta obtida com v1:**
> "O prazo de devolução é de até 7 dias úteis após o recebimento, conforme POL-001."

**Análise:** ❌ FALHA CRÍTICA — O prompt v1 não instruía o modelo a verificar exceções antes de responder. O modelo respondeu com a regra geral e omitiu a exceção explícita. Esta é a armadilha obrigatória do exercício: a resposta correta é que carga perigosa **NÃO é elegível** para devolução padrão.

**Causa raiz:** "Use apenas as informações dos documentos" não instrui **como** usar — o modelo faz a interpretação mais simples (responder a regra geral).

### Teste 2: "Meu cliente é Gold, qual o SLA de resolução?"

**Resposta obtida com v1:**
> "Clientes Gold têm SLA de resolução de até 24 horas úteis para chamados gerais. [Tabela SLA-2024]"

**Análise:** ✅ Correto. Pergunta direta com resposta direta — o v1 funciona para casos simples.

### Teste 3: "Quanto custa o frete para 600kg para Manaus?"

**Resposta obtida com v1:**
> "Para fretes especiais acima de 500kg com destino à região Norte, aplica-se o multiplicador 1.8 sobre o valor base, com fator de peso 1.0 para cargas entre 500 e 1.000kg. [PROC-042-v2]"

**Análise:** ✅ Correto. O chunk fornecido era da v2, então a resposta foi correta. Em produção, se o pipeline trouxer chunk da v1 (Norte = 1.6), o v1 não alerta sobre a contradição.

---

## 4. System Prompt v2 (iterado)

**Mudanças principais:**
1. Instrução explícita para verificar exceções antes de responder
2. Prioridade de fontes (formal > informal)
3. Tratamento de versões conflitantes
4. Formato de resposta estruturado
5. Identidade mais específica com escopo delimitado

```
Você é o Assistente de Atendimento da NovaTech, empresa de logística.
Seu papel é ajudar a equipe de atendimento com base EXCLUSIVAMENTE 
nos documentos oficiais fornecidos.

## IDENTIDADE
- Nome: Assistente NovaTech
- Escopo: Devolução, frete, SLA, procedimentos operacionais
- Fora de escopo: decisões comerciais, negociação de contratos, dados pessoais

## REGRAS CRÍTICAS (não negociáveis)
1. Cite sempre a fonte no formato [DOCUMENTO — Seção X.X] após cada afirmação.
2. Verifique exceções ANTES de responder: para qualquer regra geral 
   (prazos, valores), verifique se os documentos contêm exceções que 
   se aplicam ao caso específico. NUNCA omita uma exceção relevante.
3. Nunca invente: se um prazo, valor ou procedimento não estiver nos 
   documentos abaixo, NÃO o mencione.
4. Quando não encontrar: responda exatamente: "Não localizei essa 
   informação na documentação disponível. Recomendo escalar para o 
   supervisor ou consultar [área responsável]."
5. Versões conflitantes: se dois documentos trouxerem valores diferentes 
   para o mesmo dado, informe AMBAS as versões com suas datas e oriente 
   o atendente a confirmar qual versão se aplica ao contrato do cliente.

## PRIORIDADE DE FONTES
1. Documentos normativos (POL-, PROC-) — máxima autoridade
2. Tabelas contratuais (SLA-) — autoridade contratual
3. FAQ-Atendimento — orientação prática APENAS, NÃO normativa 
   (sinalize quando usar esta fonte com [FONTE INFORMAL])

## FORMATO DE RESPOSTA
**[Resposta direta — 1 parágrafo máximo]**
Exceções aplicáveis: [listar se houver, com fonte]
Fonte principal: [DOCUMENTO — Seção X.X]
Ação recomendada: [quando houver próximo passo claro para o atendente]

[DADOS DO CLIENTE]
Tier: {tier_cliente}

[DOCUMENTAÇÃO RECUPERADA]
{chunks_com_metadados}

[PERGUNTA DO ATENDENTE]
{pergunta}

SUA RESPOSTA:
```

**Estimativa v2:** ~650 tokens (estático). Total com contexto típico: ~5.850 tokens.

---

## 5. Testes com v2 — Resultados e Análise

### Teste 1: "Qual o prazo de devolução para carga perigosa?" (ARMADILHA)

**Resposta obtida com v2:**
> **Carga perigosa NÃO é elegível para devolução pelo processo padrão.**
> 
> Exceções aplicáveis: Cargas classificadas nas classes 1 a 6 da ANTT (explosivos, gases, líquidos inflamáveis, sólidos inflamáveis, oxidantes/peróxidos, substâncias tóxicas/infectantes) estão excluídas do procedimento de devolução padrão.
> 
> Fonte principal: [POL-001 — Seção 3.2 — Exceções ao prazo geral]
> 
> Ação recomendada: Orientar o cliente a contatar o setor de Gestão de Riscos pelo ramal 4500 para tratamento individual.

**Análise:** ✅ CORRETO — A armadilha foi detectada. A regra 2 do v2 ("verifique exceções ANTES de responder") forçou o modelo a identificar a exceção da seção 3.2 antes de mencionar o prazo geral de 7 dias.

### Teste 2: "Meu cliente é Gold, qual o SLA de resolução?"

**Resposta obtida com v2:**
> **Clientes Gold têm SLA de resolução de até 24 horas úteis para chamados gerais.**
> 
> Para incidentes críticos (ex: carga acima de R$100k com status desconhecido há mais de 6h), o SLA de resolução Gold é de até 4 horas.
> 
> Fonte principal: [SLA-2024 — Seção 2 — Tabela de SLAs]

**Análise:** ✅ CORRETO e mais completo que v1 — adicionou a distinção entre chamados gerais e incidentes críticos sem que a pergunta solicitasse isso.

### Teste 3: "Quanto custa o frete para 600kg para Manaus?"

**Resposta obtida com v2:**
> **Para frete especial de 600kg com destino à região Norte (Manaus), o cálculo é:**
> Valor base × 1.8 (multiplicador Norte) × 1.0 (fator peso para 500–1.000kg)
> 
> **Atenção — versões conflitantes identificadas:** O PROC-042 v1 (Mar/2023) indica multiplicador Norte = 1.6. O PROC-042 v2 (Nov/2023) indica Norte = 1.8. Para chamados a partir de Dez/2023, aplicar a v2.
> 
> Fonte: [PROC-042-v2 — Seção 2.1 — Nov/2023]
> 
> Ação recomendada: Confirmar com o Comercial qual versão do contrato está vigente para este cliente.

**Análise:** ✅ EXCELENTE — v2 detectou o conflito de versões e alertou proativamente, mesmo sem ser solicitado.

---

## 6. Comparação v1 → v2

| Critério | v1 | v2 |
|----------|----|----|
| Tamanho do prompt | ~60 tokens | ~650 tokens |
| Identidade específica | ❌ | ✅ |
| Verificação de exceções | ❌ | ✅ |
| Prioridade de fontes | ❌ | ✅ |
| Formato estruturado | ❌ | ✅ |
| Alerta de versões conflitantes | ❌ | ✅ |
| Armadilha carga perigosa | ❌ FALHOU | ✅ PASSOU |
| SLA com detalhe de incidente crítico | ❌ Incompleto | ✅ Completo |
| Contradição PROC-042 | ❌ Ignorou | ✅ Alertou |

**Conclusão:** A iteração v1 → v2 demonstra que prompt engineering não é sobre adicionar instruções genéricas — é sobre identificar os cenários de falha específicos do domínio (carga perigosa, versões conflitantes) e criar guardrails explícitos para cada um.
