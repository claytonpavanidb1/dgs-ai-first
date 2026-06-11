# EX-2.2 — Revisão Crítica: handler.ts e validator.ts

Revisão dos arquivos gerados em `src/functions/query/handler.ts` e `src/functions/query/validator.ts`.
Foram identificados 2 problemas reais que necessitariam de ajuste num code review de produção.

---

## Problema 1 — Internals do Zod vazam para o cliente na resposta 400

**Arquivo:** `src/functions/query/handler.ts`, linha 29

**Código com o problema:**
```typescript
return {
  status: 400,
  jsonBody: { error: "Validation failed", details: parsed.error.issues },
//                                                 ^^^^^^^^^^^^^^^^^^^^
//                                         ZodIssue[] completo, com campos internos
};
```

**Por que é um problema concreto:**

`parsed.error.issues` é um array de `ZodIssue`. Cada objeto contém campos internos do Zod que não fazem parte do contrato público da API:

```json
{
  "code": "too_small",
  "minimum": 1,
  "type": "string",
  "inclusive": true,
  "exact": false,
  "message": "question must be a non-empty string",
  "path": ["question"]
}
```

Os campos `code`, `minimum`, `type`, `inclusive` e `exact` são detalhes de implementação da biblioteca Zod. Expô-los no response body tem dois efeitos negativos concretos:

1. **Quebra de contrato por upgrade:** se a versão do Zod mudar os nomes internos dos campos (`code`, `minimum`), o shape do response 400 muda sem o time ter feito nenhuma alteração intencional na API. Clientes que parseiam a resposta quebram silenciosamente.
2. **Information disclosure:** `"minimum": 1, "type": "string"` revela a estrutura do schema de validação para qualquer cliente que inspecione o response — informação desnecessária e potencialmente útil para reconhecimento de superfície de ataque.

**Como corrigir:**

Mapear para uma estrutura estável que expõe apenas `field` e `message`:

```typescript
// handler.ts, linha 27-30
if (!parsed.success) {
  log.warn({ issues: parsed.error.issues }, "Invalid input");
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

Response resultante — shape estável e sem internals do Zod:
```json
{
  "error": "Validation failed",
  "details": [
    { "field": "question", "message": "question must be a non-empty string" }
  ]
}
```

---

## Problema 2 — Ausência de try/catch global: erros não tratados retornam HTTP 500 sem estrutura padronizada

**Arquivo:** `src/functions/query/handler.ts`, linha 40 (e toda a lógica futura das TASK-002–006)

**Código com o problema:**
```typescript
  log.info({ question: parsed.data.question }, "Query received");

  // TASK-002 ... TASK-006 ...
  throw new Error("Not implemented — pending TASK-002 through TASK-006");
  // ^ qualquer exceção não capturada aqui vira HTTP 500 sem corpo estruturado
```

**Por que é um problema concreto:**

O handler trata explicitamente os caminhos de erro `400` com respostas JSON estruturadas `{ error, details }`. Mas não há nenhum `try/catch` envolvendo a lógica principal. Quando uma exceção não capturada sobe, o runtime do Azure Functions a intercepta e devolve HTTP 500 com seu próprio formato de erro — que **não** é `{ "error": "..." }`.

Isso produz dois problemas concretos e imediatos:

1. **Inconsistência de contrato:** os erros `400` têm `application/json` com `{ error, details }`. Os erros `500` têm o formato interno do Azure Functions (`{"Message": "An error has occurred."}` ou similar). Qualquer client que faz `response.json().error` para tratar erros vai quebrar nos 500s.

2. **Log ausente antes do crash:** como não há `catch`, o `pino` nunca registra a exceção. O erro vai aparecer apenas nos logs da plataforma Azure, sem o `invocationId` nem o contexto de negócio que o `log.child(...)` adicionaria. Isso dificulta o diagnóstico em produção.

Já no estado atual (stub com `throw new Error("Not implemented")`), qualquer chamada ao endpoint em staging retorna 500 sem corpo JSON, o que pode confundir integrações e testes automatizados que esperam `Content-Type: application/json`.

**Como corrigir:**

Envolver toda a lógica pós-validação em um try/catch que retorna `HttpResponseInit` estruturado:

```typescript
  log.info({ question: parsed.data.question }, "Query received");

  try {
    // TASK-002: generate embedding via Azure OpenAI
    // TASK-003: search top-5 chunks via Azure AI Search
    // TASK-004: build prompt respecting context budget (ADR-0002)
    // TASK-005: resolve contradictory docs by data_vigencia (ADR-0003)
    // TASK-006: call chat completions and return { answer, source_document }
    throw new Error("Not implemented — pending TASK-002 through TASK-006");
  } catch (err) {
    log.error({ err }, "Unhandled error in queryHandler");
    return {
      status: 500,
      jsonBody: { error: "Internal server error" },
    };
  }
```

Com isso, todo path de erro — 400 ou 500 — devolve `application/json` com a mesma chave `error`, o `invocationId` aparece em todos os logs de falha, e o cliente nunca recebe um body inesperado.
