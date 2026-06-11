# Skill: typescript-conventions

## 1. Contexto

Esta skill se aplica a **todo arquivo `.ts` ou `.tsx` gerado ou modificado** no projeto `novatech-assistant`. É a skill base da qual todas as outras dependem. Qualquer agente que gere código TypeScript neste projeto deve carregar esta skill antes de produzir qualquer artefato.

Stack: TypeScript 5.x com `"strict": true`, módulos ESM (`"module": "ESNext"`), Node 20+, Azure Functions v4, Zod 3.x, pino.

---

## 2. Frase-ativação

Esta skill é carregada automaticamente quando o prompt contém qualquer um dos termos:

- "implemente", "crie função", "adicione tipo", "refatore"
- "handler", "validator", "service", "schema"
- qualquer referência a um arquivo `.ts` ou `.tsx`
- qualquer tarefa do backlog que envolva código (TASK-001 a TASK-007)

---

## 3. Regras prescritivas

### Tipagem

1. **DEVE** tipar explicitamente todos os parâmetros de funções exportadas ou assíncronas.
2. **NÃO DEVE** usar `as any` em nenhuma circunstância. Use `unknown` e narrowing, ou crie o tipo correto.
3. **DEVE** preferir tipos discriminados (`type Result<T> = { ok: true; data: T } | { ok: false; error: string }`) a unions simples ou `any`.
4. **DEVE** tipar o retorno de toda função `async` como `Promise<T>` com `T` explícito.
5. **NÃO DEVE** usar `!` (non-null assertion) sem um comentário explicando por que o valor nunca é nulo naquele ponto.

### Módulos e imports

6. **DEVE** usar `import` ESM. **NÃO DEVE** usar `require()` — o projeto é `"type": "module"`.
7. **DEVE** incluir a extensão `.js` em imports relativos (necessário para ESM): `import { foo } from "./foo.js"`.
8. **NÃO DEVE** importar tipos em runtime. Use `import type { Foo } from "./foo.js"` para imports usados apenas em tipos.

### Logging

9. **DEVE** usar `pino` para todo logging. **NÃO DEVE** usar `console.log`, `console.error`, `console.warn` ou `console.info` em nenhuma circunstância.
10. **DEVE** criar o logger com nome do módulo: `pino({ name: "nome-do-modulo" })`.
11. **DEVE** passar dados estruturados como primeiro argumento: `log.info({ chunkCount: 5 }, "Chunks retrieved")`. **NÃO DEVE** concatenar strings: `log.info("Retrieved " + count + " chunks")`.
12. **DEVE** criar `log.child({ invocationId })` por invocação em handlers, não reutilizar o logger raiz diretamente.

### Tratamento de erros

13. **DEVE** tipar o parâmetro `catch`: `catch (err: unknown)` ou `catch (err)` (TypeScript 4.4+ infere `unknown` com `useUnknownInCatchVariables: true`, implícito em `strict`).
14. **NÃO DEVE** deixar bloco `catch` vazio. Sempre logar com `log.error({ err }, "mensagem")`.
15. **NÃO DEVE** relançar erros genéricos sem contexto. Adicione informação: `throw new EmbeddingError("Failed to embed question", { cause: err })`.

### Async/Await

16. **DEVE** usar `async/await`. **NÃO DEVE** misturar `.then()/.catch()` com `async/await` no mesmo fluxo.
17. **NÃO DEVE** criar `new Promise((resolve, reject) => ...)` quando a API já é baseada em Promises.

### Zod

18. **DEVE** usar `safeParse` em boundaries de entrada (HTTP, queue). **NÃO DEVE** usar `parse` (que lança) em handlers HTTP — retorne 400 explícito.
19. **NÃO DEVE** enviar `ZodIssue[]` diretamente ao cliente. Mapeie para `{ field, message }` antes de serializar.

---

## 4. Exemplos DO ✅

### 4.1 — Parâmetros tipados e retorno Promise explícito

```typescript
// DO: parâmetros e retorno explícitos
import type { DocumentChunk } from "../shared/types.js";

async function buildPrompt(
  chunks: DocumentChunk[],
  question: string,
  systemPrompt: string
): Promise<string> {
  const context = chunks.map((c) => c.content).join("\n\n");
  return `${systemPrompt}\n\nContext:\n${context}\n\nQuestion: ${question}`;
}
```

### 4.2 — Tipo discriminado em vez de `any`

```typescript
// DO: union discriminada — TypeScript estreita o tipo no if/else
type EmbedResult =
  | { ok: true; vector: number[] }
  | { ok: false; error: string; statusCode: number };

async function embed(text: string): Promise<EmbedResult> {
  try {
    const vector = await callAzureOpenAI(text);
    return { ok: true, vector };
  } catch (err: unknown) {
    const status = err instanceof ApiError ? err.statusCode : 500;
    return { ok: false, error: "Embedding failed", statusCode: status };
  }
}

// Consumidor: narrowing seguro
const result = await embed(question);
if (!result.ok) {
  log.error({ statusCode: result.statusCode }, result.error);
  return { status: 502, jsonBody: { error: "Upstream error" } };
}
const vector: number[] = result.vector; // TypeScript sabe que é number[]
```

### 4.3 — Logging estruturado com pino

```typescript
// DO: dados estruturados como objeto, mensagem separada
import pino from "pino";

const logger = pino({ name: "search-service" });

async function searchChunks(vector: number[], invocationId: string): Promise<DocumentChunk[]> {
  const log = logger.child({ invocationId });
  const start = performance.now();

  const results = await searchClient.search("*", { vector, top: 5 });

  log.info(
    { chunksReturned: results.length, durationMs: Math.round(performance.now() - start) },
    "Chunks retrieved"
  );

  return results;
}
```

### 4.4 — Import ESM com extensão `.js`

```typescript
// DO: extensão .js obrigatória em imports relativos (ESM)
import { validateQueryInput } from "./validator.js";
import type { QueryInput } from "./validator.js";
import { logger } from "../../shared/logger.js";
```

### 4.5 — Zod com `safeParse` e mapeamento de erros

```typescript
// DO: safeParse + mapeamento limpo para o cliente
import { z } from "zod";

const InputSchema = z.object({
  question: z.string().min(1, "question must be a non-empty string"),
});

const parsed = InputSchema.safeParse(body);
if (!parsed.success) {
  return {
    status: 400,
    jsonBody: {
      error: "Validation failed",
      details: parsed.error.issues.map((i) => ({
        field: i.path.join(".") || "body",
        message: i.message,
      })),
    },
  };
}
```

---

## 5. Exemplos DON'T ❌

### 5.1 — `as any` para escapar de tipagem

```typescript
// DON'T: as any apaga type safety em runtime
const results = response.value as any;
const chunks = results.map((r: any) => r.content); // any se propaga

// DON'T: forçar tipo que pode estar errado
const config = process.env as { AZURE_SEARCH_KEY: string }; // process.env é Record<string, string | undefined>
```

### 5.2 — `console.log` em vez de pino

```typescript
// DON'T: console.log não tem nível, não é estruturado, vai para stdout sem metadados
console.log("Query received:", question);
console.error("Search failed:", err);
console.warn("No chunks found");

// DON'T: interpolação de string em vez de objeto estruturado
logger.info("Retrieved " + chunks.length + " chunks in " + durationMs + "ms");
```

### 5.3 — `require()` em módulo ESM

```typescript
// DON'T: require() é CJS — não funciona com "type": "module"
const { SearchClient } = require("@azure/search-documents");
const pino = require("pino");

// DON'T: dynamic require para evitar tipagem
const handler = require(`./handlers/${name}`); // injection risk + CJS
```

### 5.4 — Parâmetros implícitos em funções

```typescript
// DON'T: TypeScript infere `any` com strict; quebra type safety do caller
async function queryHandler(request, context) {
  const body = await request.json(); // request: any → sem autocomplete, sem checagem
}

// DON'T: parâmetro de callback sem tipo
chunks.forEach((chunk) => {  // chunk: any se DocumentChunk[] não foi tipar o array
  process(chunk.conteudo);   // typo passa em silêncio
});
```

### 5.5 — Bloco `catch` vazio ou engolindo erro

```typescript
// DON'T: erro silenciado — nunca saberemos o que falhou
try {
  await indexDocument(doc);
} catch (e) {
  // silently ignore
}

// DON'T: relançar sem contexto perde o stack original
try {
  const embedding = await embed(text);
} catch (err) {
  throw new Error("failed"); // perdeu o erro original e o stack trace
}
```

### 5.6 — `Promise` sem tipo de retorno explícito

```typescript
// DON'T: retorno implícito — TypeScript infere Promise<any> quando há any interno
async function generateEmbedding(text: string) { // Promise<???> implícito
  const response = await client.post("/embeddings", { input: text });
  return response.data.data[0].embedding; // data: any → retorno: any
}

// DON'T: mistura then/catch com await
async function search(vector: number[]) {
  return client
    .search(vector)
    .then((r) => r.results) // .then dentro de async cria ambiguidade de erro
    .catch((e) => null);    // engole erro silenciosamente
}
```

---

## 6. Anti-padrões específicos de LLMs

Os padrões abaixo são gerados sistematicamente por Copilot e Claude quando não há skill carregada. Cada um representa uma falha real que ocorreu em geração automática de código.

| Anti-padrão | Por que LLMs geram | Impacto real | Correção obrigatória |
|---|---|---|---|
| `as any` em response bodies | LLM não conhece o tipo exato da resposta da API Azure | Type safety zerada; erros de shape chegam em produção | Definir interface para o response; usar `unknown` + type guard |
| `console.log(...)` | Pattern mais comum em exemplos de tutorial | Logs sem nível, sem invocationId, sem JSON estruturado | Substituir por `log.info/warn/error({ ... }, "msg")` |
| `require("...")` | LLM treinado em repositórios CJS antigos | Erro de runtime `require is not defined` em ESM | `import ... from "...js"` |
| Parâmetros `(req, res)` sem tipo | Assinatura de Express, que o LLM confunde com Azure Functions v4 | Autocomplete quebrado; handler errado aceita qualquer chamada | `(request: HttpRequest, context: InvocationContext)` |
| `catch (e) {}` vazio | LLM gera happy path e não pensa no error path | Falhas silenciosas impossíveis de diagnosticar | `catch (err: unknown) { log.error({ err }, "msg"); return 500; }` |
| `async function foo(x: string)` sem retorno | LLM esquece o tipo de retorno quando há `any` interno | TypeScript infere `Promise<any>` sem warning | Sempre declarar `Promise<TipoExplícito>` |
| `ZodIssue[]` no response body | LLM retorna `parsed.error.issues` diretamente | Vaza internals do Zod (`code`, `minimum`, `inclusive`) | Mapear para `{ field, message }` antes de serializar |
