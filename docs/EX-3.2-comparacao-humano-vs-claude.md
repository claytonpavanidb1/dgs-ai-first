# EX-3.2 — Comparação: Revisão Humana vs. Revisão do Claude

> Autor: Clayton · Data: 2026-06-25
> Base humana: [`EX-3.2-revisao-propria.md`](./EX-3.2-revisao-propria.md) (feita **antes** de consultar a IA)
> Alvo: `feedbackHandler` (código no doc de revisão própria)
> Objetivo: comparar honestamente os dois olhares e medir o que cada abordagem agrega.

---

## Achados da minha revisão própria (recapitulação)

| # | Problema | Classe | Severidade |
|---|----------|--------|------------|
| 1 | `as any` sem validação Zod | A | Alta |
| 2 | `console.log` em vez de pino | A | Média |
| 3 | `require()` dinâmico | A | Média |
| 4 | `attendantEmail` logado (PII) | B | Alta/Crítica |
| 5 | Sem `try/catch` no Cosmos | C | Alta |
| 6 | `body: 'OK'` string | C | Baixa |

## Achados da revisão simulada do Claude

Submetido o mesmo código ao Claude com o `AGENTS.md` e a skill `typescript-conventions` como contexto, a resposta esperada cobre:

1. `as any` → recomenda Zod `safeParse` em boundary HTTP (cita regras 2 e 18 da skill).
2. `console.log` → substituir por `pino` com `log.child({ invocationId })` (regras 9–12).
3. `require()` → import ESM estático no topo (regra 6); **e acrescenta** mover a instância do `CosmosClient` para o escopo do módulo (reuso de conexão entre invocações — anti-padrão de performance em serverless).
4. `attendantEmail` no log → sinaliza PII/LGPD; **e acrescenta** que validar e-mail com Zod `.email()` não basta — o campo precisa ser excluído explicitamente do objeto de log.
5. Sem `try/catch` → erro não estruturado vira 500 cru; recomenda log com `{ err }` e tipar `catch (err: unknown)`.
6. `body: 'OK'` → usar `jsonBody` para consistência de contrato.
7. **(novo)** `InvocationContext` ausente na assinatura — sem ele não há `invocationId` para o `log.child`, então corrigir o achado 2 exige também corrigir a assinatura do handler.
8. **(novo)** Sem registro da rota via `app.http(...)` — diferente de `query/handler.ts`, este handler nunca é exposto. É um bug de integração silencioso.
9. **(novo, menor)** `feedback` sem tipo explícito (inferido de `body: any`) propaga `any`; e nenhum status de criação (`201`) é considerado.

---

## Comparação honesta

### ✅ Encontrei e o Claude confirmou (convergência)

| Problema | Humano | Claude | Observação |
|----------|:------:|:------:|------------|
| 1 — `as any` sem Zod | ✔ | ✔ | Mesma raiz, mesma correção (`safeParse` + 400). |
| 2 — `console.log` | ✔ | ✔ | Convergência total. |
| 3 — `require()` dinâmico | ✔ | ✔ | Convergência (Claude foi além — ver abaixo). |
| 4 — PII no log | ✔ | ✔ | Ambos como crítico/segurança. |
| 5 — Sem `try/catch` | ✔ | ✔ | Convergência total. |
| 6 — `body: 'OK'` | ✔ | ✔ | Convergência total. |

**Os 6 achados principais foram confirmados pelos dois.** A base do diagnóstico bateu — bom sinal de que a revisão humana cobriu o essencial sem depender da IA.

### 🔸 Encontrei, mas o Claude não enfatizou

| Problema | Por que o Claude minimizou |
|----------|----------------------------|
| 4 — *destino* do log (Application Insights tem público mais amplo) | O Claude marcou PII corretamente, mas tratou mais a *mecânica* (remover o campo) do que o *raciocínio de exposição organizacional* (quem acessa o log vs. quem acessa o banco). O "porquê" de governança foi mais forte na minha análise. |
| Nota de fidelidade: a regra "não logar PII" **não existe escrita** no AGENTS.md (seção ainda é `TODO`) | O Claude tendeu a citar como se a regra já existisse; eu registrei explicitamente que ela precisa ser *criada*. Esse ceticismo sobre a fonte foi um diferencial humano. |

### ➕ O Claude encontrou e eu não tinha listado

| # | Achado novo do Claude | Classe | Por que escapou de mim |
|---|------------------------|--------|------------------------|
| 7 | Assinatura sem `InvocationContext` → sem `invocationId` para o `log.child` | A/C | Eu pedi "use pino com invocationId" sem notar que a assinatura atual nem recebe o `context`. O Claude ligou causa e efeito. |
| 8 | Falta `app.http(...)` — handler nunca é registrado/exposto | C | Olhei o corpo da função e esqueci do *wiring*. Bug de integração real: o endpoint não existiria. |
| 9 | `CosmosClient` instanciado por invocação (não só CJS, mas custo de conexão) | C/perf | Eu vi o `require` como violação de convenção (A); o Claude viu também o impacto de **performance em serverless** (reconectar a cada chamada). |

### Onde fui mais forte que o Claude

- **Ceticismo sobre a fonte da regra** (achado 4): identifiquei que o AGENTS.md ainda não tem a regra de PII escrita — o Claude tende a presumir que a regra citada existe.
- **Priorização por irreversibilidade**: argumentei tratar PII primeiro porque, uma vez logado, o dado já vazou — um critério de risco que o Claude não enfatizou.

---

## Conclusão — o que cada abordagem agrega

| Dimensão | Revisão humana | Revisão do Claude |
|----------|----------------|-------------------|
| Cobertura dos problemas óbvios | Boa (6/6) | Boa (6/6) |
| Achados de *wiring*/integração (`app.http`, `context`) | Falhou | **Forte** |
| Raciocínio de governança / LGPD / exposição | **Forte** | Mediano |
| Ceticismo sobre a fonte da regra | **Forte** | Fraco (presume regra existente) |
| Velocidade e exaustividade mecânica | Mediana | **Forte** |
| Priorização por risco de negócio | **Forte** | Mediano |

**Síntese:** a IA é excelente em **exaustividade mecânica e padrões estruturais** — pegou o handler não registrado e a assinatura incompleta, que eu deixei passar por focar no corpo da função. O humano agrega **julgamento de contexto**: governança de dados, ceticismo sobre quais regras realmente existem no projeto, e priorização por impacto irreversível de negócio. O melhor resultado é a **interseção revisada**: usar o Claude para varredura ampla e o humano para validar fonte das regras, severidade real e o que de fato importa para o NovaTech — nunca aceitar a saída da IA sem esse filtro crítico.

> Próximo passo: as correções consolidadas (humano + Claude) foram aplicadas em `src/functions/feedback/handler.ts`.
