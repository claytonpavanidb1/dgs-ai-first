# dgs-ai-first — Cenário 3 (Branch: cenario-3)
## Trilha de Certificação AI First — DB1 Global Software

**Papel:** Desenvolvedor  
**Exercícios:** 3.1, 3.2 — Fase de Governança e Validação  
**Projeto:** NovaTech — Assistente de Atendimento com RAG  
**Prazo de entrega:** 27/06  

---

## Contexto

Fase de governança do assistente NovaTech. Com o pipeline RAG funcional e os endpoints implementados (cenários 1 e 2), esta fase implementa o harness de validação determinístico e aplica revisão crítica ao código gerado por IA.

O princípio que orienta o cenário é **prompt ≠ código**: guardrails que vivem apenas no prompt são *probabilísticos* (o modelo *tende* a obedecer, mas pode falhar sob paráfrase, contexto longo ou amostragem); guardrails materializados em código são *determinísticos* (sempre executam, com o mesmo resultado para a mesma entrada, e são auditáveis e testáveis).

---

## Estrutura do repositório (cenario-3/)
```
cenario-3/
├── docs/
│   ├── EX-3.1-code-review.md             ← Dev 3.1: code review do harness de validação
│   ├── EX-3.2-revisao-propria.md         ← Dev 3.2: revisão própria (antes da IA) do feedbackHandler
│   └── EX-3.2-comparacao-humano-vs-claude.md ← Dev 3.2: comparação revisão humana × Claude
└── src/
    ├── services/
    │   └── response-validator.ts         ← Dev 3.1: harness de validação de structured output (alvo do review)
    └── functions/
        └── feedback/
            ├── handler.ts                ← Dev 3.2: handler com correções consolidadas (humano + Claude)
            └── validator.ts              ← Dev 3.2: schema Zod de input do feedback
```

---

## Exercícios entregues

### Dev 3.1 — Code review do harness de validação determinístico
Revisão crítica de `src/services/response-validator.ts`, o harness que valida 100% das respostas do assistente (structured output + guardrails de segurança). A revisão parte do princípio **prompt ≠ código**: a regra de carga perigosa do Cenário 1 foi materializada como guardrail determinístico, então a qualidade passa a ser a qualidade da *lógica* do guardrail.

Achados:
- **Hipótese descartada** — `.strict()` no schema Zod **já presente**: payload com campo extra (`debug_info`) é rejeitado e cai no `SAFE_FALLBACK`. Sem ação.
- **Problema 1 (falso negativo crítico)** — detecção de "carga perigosa" / "devolução" estreita demais: regex literais não cobriam sinônimos do domínio (*mercadoria/produto/material perigoso*, *devolver/retornar/estorno*). Uma resposta perigosa parafraseada passaria direto. **Corrigido** com padrões generalizados (sinônimos + flexões + `\b` para evitar *descarga*).
- **Problema 2 (falso positivo de bloqueio)** — padrão de negativa não casava o termo canônico **"inelegível"** (com acento), bloqueando respostas corretas e empurrando-as ao `SAFE_FALLBACK`. **Corrigido** aceitando a forma acentuada e termos equivalentes (*proibido*, *vetado*, *recusado*).

Follow-up recomendado: `tests/response-validator.test.ts` para transformar os guardrails determinísticos em rede de regressão permanente.

### Dev 3.2 — Revisão própria × revisão da IA
Revisão crítica do `feedbackHandler` feita **antes** de qualquer consulta ao Claude, classificando cada achado como **(A)** violação de AGENTS.md, **(B)** segurança/privacidade ou **(C)** bug potencial — seguida da comparação honesta com a revisão da IA.

Revisão humana — 6 achados:
1. `as any` sem validação Zod (A, Alta)
2. `console.log` em vez de `pino` (A, Média)
3. `require()` dinâmico em projeto ESM (A, Média)
4. `attendantEmail` (PII) logado — LGPD/GDPR (B, Crítica)
5. Ausência de `try/catch` na escrita ao Cosmos (C, Alta)
6. `body: 'OK'` como string em vez de `jsonBody` (C, Baixa)

Comparação humano × Claude:
- **Convergência total** nos 6 achados principais — a base humana cobriu o essencial sem depender da IA.
- **A IA acrescentou** achados de *wiring*/integração que escaparam ao foco humano no corpo da função: assinatura sem `InvocationContext` (sem `invocationId` para `log.child`), ausência de `app.http(...)` (handler nunca registrado), e o custo de instanciar o `CosmosClient` por invocação.
- **O humano foi mais forte** no julgamento de contexto: raciocínio de exposição organizacional do log (Application Insights tem público mais amplo que o banco), ceticismo sobre a fonte da regra (a regra de PII ainda é `TODO` no AGENTS.md — não citá-la como se já existisse) e priorização por irreversibilidade (PII vazado é irreversível → tratar primeiro).

**Síntese:** a IA entrega exaustividade mecânica e padrões estruturais; o humano agrega julgamento de governança, ceticismo sobre as regras reais do projeto e priorização por risco de negócio. O melhor resultado é a interseção revisada — nunca aceitar a saída da IA sem o filtro crítico humano. As correções consolidadas (humano + Claude) foram aplicadas em `src/functions/feedback/handler.ts`.

---

## Ferramentas utilizadas

| Ferramenta | Uso |
|------------|-----|
| Claude Code (CLI) | Agente de revisão e correção — code review, revisão crítica e aplicação das correções |
| Zod | Validação determinística de structured output e de input HTTP |
| Git Bash | Commits, branches e push para o GitHub |

> **Nota:** a revisão do Cenário 3 trata o código gerado por IA como insumo, não como verdade — todo achado da IA passou por validação humana de fonte, severidade e relevância para o NovaTech.

---

## Conexão com cenários anteriores

- **Cenário 1** — protótipo RAG (ChromaDB/TF-IDF) que validou a abordagem e identificou a regra de segurança de carga perigosa.
- **Cenário 2** — MCP servers, SDD (specs/tasks), endpoints em Azure Functions v4 + Zod e estratégia de skills.
- **Cenário 3** — governança: o guardrail de carga perigosa vira código determinístico revisado (EX-3.1) e o código gerado por IA passa por revisão crítica humana (EX-3.2).
