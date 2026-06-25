# EX-3.2 — Revisão Própria e Independente: `feedbackHandler`

> Autor: Clayton · Data: 2026-06-25
> **Análise feita ANTES de qualquer consulta ao Claude** — registro do raciocínio próprio do desenvolvedor.
> Objetivo: revisar criticamente o código abaixo e classificar cada achado como
> **(A) Violação AGENTS.md**, **(B) Problema de segurança** ou **(C) Bug potencial**.

## Código analisado

```typescript
import { app, HttpRequest, HttpResponseInit } from '@azure/functions';

export async function feedbackHandler(
  request: HttpRequest
): Promise<HttpResponseInit> {
  const body = await request.json() as any;

  const feedback = {
    queryId: body.queryId,
    rating: body.rating,
    comment: body.comment,
    attendantEmail: body.attendantEmail,
    timestamp: new Date().toISOString()
  };

  console.log('Feedback recebido:', JSON.stringify(feedback));

  const { CosmosClient } = require('@azure/cosmos');
  const client = new CosmosClient(process.env.COSMOS_CONNECTION_STRING);
  const database = client.database('novatech');
  const container = database.container('feedbacks');

  await container.items.create(feedback);

  return { status: 200, body: 'OK' };
}
```

---

## Tabela de achados

| # | Problema | Classificação | Impacto | Severidade |
|---|----------|---------------|---------|------------|
| 1 | `await request.json() as any` sem validação Zod | **(A)** Violação AGENTS.md | Qualquer payload — malformado ou malicioso — passa direto para o Cosmos sem checagem de tipo/forma. Type safety zerada; `body.rating` poderia ser string, objeto ou `undefined`. | **Alta** |
| 2 | `console.log('Feedback recebido:', ...)` em vez de `pino` | **(A)** Violação AGENTS.md | Log sem nível, sem `invocationId`, sem JSON estruturado. Vira ruído em stdout, fora do padrão de observabilidade do projeto. | **Média** |
| 3 | `require('@azure/cosmos')` dinâmico dentro da função | **(A)** Violação AGENTS.md | `require()` é CJS e o projeto é `"type": "module"` → risco de `require is not defined` em runtime. Import dentro da função impede tree-shaking e análise estática, e reconecta ao Cosmos a cada invocação. | **Média** |
| 4 | `attendantEmail` incluído no objeto logado | **(B)** Segurança / Privacidade | E-mail é dado pessoal. Logs vão para Application Insights / Log Analytics, acessíveis a mais gente que o sistema principal → exposição de PII. Violação de LGPD/GDPR (minimização e finalidade). | **Alta (Crítica)** |
| 5 | Ausência de `try/catch` na escrita ao Cosmos | **(C)** Bug potencial | Se o Cosmos falhar (timeout, throttling 429, connection string inválida), a exceção sobe sem captura → Azure Functions devolve 500 cru, sem corpo JSON estruturado e sem log de erro com contexto. | **Alta** |
| 6 | `return { status: 200, body: 'OK' }` como string | **(C)** Bug potencial | O padrão do projeto retorna JSON (`jsonBody`). String simples quebra clients que fazem `response.json()` e gera `Content-Type` inconsistente com os demais endpoints. | **Baixa** |

---

## Detalhamento por achado

### 1 — `as any` sem validação Zod  · (A)
A skill `typescript-conventions` (regra 2) é categórica: **"NÃO DEVE usar `as any` em nenhuma circunstância"**, e a regra 18 exige `safeParse` em boundaries de entrada HTTP. Aqui o body não é validado de forma alguma: `queryId`, `rating` e `comment` são copiados direto do payload não confiável para o documento persistido. Um `rating: { "$gt": "" }` ou um `comment` gigante entra no Cosmos sem barreira.
**Correção esperada:** definir `FeedbackInputSchema` (Zod) e usar `safeParse`, retornando `400` estruturado quando inválido — exatamente o padrão já usado em `src/functions/query/validator.ts`.

### 2 — `console.log` em vez de pino  · (A)
Regra 9 da skill: **"NÃO DEVE usar `console.log`/`error`/`warn`/`info` em nenhuma circunstância"**; regras 10–12 exigem `pino({ name })` + `log.child({ invocationId })`. Além de violar a convenção, `console.log` impede correlacionar o evento por `invocationId`.
**Correção esperada:** `const logger = pino({ name: "feedback-handler" })` e `log.info({ queryId, rating }, "Feedback recebido")` — **sem** o e-mail (ver achado 4).

### 3 — `require()` dinâmico  · (A)
Regra 6: **"DEVE usar `import` ESM. NÃO DEVE usar `require()`"**. O `require('@azure/cosmos')` dentro do corpo da função é duplamente problemático: incompatível com ESM e instanciado a cada chamada.
**Correção esperada:** `import { CosmosClient } from "@azure/cosmos";` no topo e o client inicializado uma única vez no escopo do módulo (reaproveitamento de conexão).

### 4 — `attendantEmail` logado  · (B) — CRÍTICO
Este é o achado mais grave. O objeto `feedback` inteiro — incluindo `attendantEmail` — é serializado para o log. E-mail identifica uma pessoa física, logo é dado pessoal sob LGPD (e GDPR). O problema central é o **destino do log**: sistemas de observabilidade (Application Insights, Log Analytics) costumam ter um público de acesso mais amplo do que o banco de produção, então o PII acaba exposto a quem não deveria vê-lo, possivelmente com retenção longa.
> Observação de fidelidade: a seção "Product Rules & Guardrails" do `AGENTS.md` ainda está como `TODO`, então **não** existe hoje uma regra escrita explícita "não logar dado pessoal". A classificação como (B) se sustenta por LGPD/GDPR e pela superfície de exposição — e este achado deveria virar uma regra formal no AGENTS.md.
**Correção esperada:** nunca logar `attendantEmail`; logar apenas campos não sensíveis (`queryId`, `rating`) ou um e-mail mascarado/hash, se rastreabilidade for necessária.

### 5 — Sem tratamento de erro  · (C)
A skill (regras 13–14) exige `catch (err: unknown)` com `log.error({ err }, "msg")`. Aqui `container.items.create(feedback)` pode lançar (rede, throttling 429, credencial inválida) e nada captura. O resultado é um 500 cru do runtime, sem corpo JSON consistente com o resto da API e sem registro de erro com contexto.
**Correção esperada:** envolver a escrita em `try/catch`, logar com `log.error({ err }, "Falha ao persistir feedback")` e retornar `{ status: 500, jsonBody: { error: "Internal server error" } }`.

### 6 — Resposta `body: 'OK'` como string  · (C)
Os demais handlers do projeto respondem com `jsonBody`. Retornar uma string crua gera `Content-Type` divergente e quebra qualquer cliente que faça `await response.json()`.
**Correção esperada:** `return { status: 201, jsonBody: { status: "ok" } }` (201 por ser criação de recurso).

---

## Síntese

| Classificação | Achados | Contagem |
|---------------|---------|----------|
| **(A) Violação AGENTS.md** | 1, 2, 3 | 3 |
| **(B) Segurança / Privacidade** | 4 | 1 |
| **(C) Bug potencial** | 5, 6 | 2 |

Por severidade: **Alta/Crítica** → 1, 4, 5 · **Média** → 2, 3 · **Baixa** → 6.

**Conclusão do desenvolvedor:** o handler combina três classes de problema ao mesmo tempo — desvio de convenção, falha de privacidade e fragilidade de runtime. O achado 4 (PII em log) é o que eu trataria primeiro por ser irreversível (uma vez logado, o dado já vazou) e o achado 1 (sem Zod) é a raiz de vários outros, pois sem validação de entrada o restante do fluxo opera sobre dados não confiáveis. Esta análise será comparada com a do Claude no EX-3.3.
