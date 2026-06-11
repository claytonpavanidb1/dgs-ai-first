# Query Endpoint — Task Breakdown

> **Contexto:** O protótipo open-source do Cenário 1 (ChromaDB + TF-IDF) validou a abordagem de RAG com chunking e recuperação por similaridade. Este backlog representa o **código de produção** com Azure (Azure Functions v4, Azure OpenAI, Azure AI Search), mantendo a mesma lógica de recuperação já validada.

---

## TASK-001 — Setup do endpoint HTTP + validação de input com Zod

**Descrição:** Criar a Azure Function HTTP trigger POST `/api/query` com `handler.ts` e `validator.ts`. Implementar validação de input via Zod e logging via pino.

**Critérios de aceite:**
- `POST /api/query` com body `{ "question": "texto válido" }` retorna HTTP 200 (ainda sem resposta real — stub)
- `POST /api/query` sem o campo `question` retorna HTTP 400 com body `{ "error": "Validation failed", "details": [...] }`
- `POST /api/query` com `question: ""` (string vazia) retorna HTTP 400
- `POST /api/query` com body não-JSON retorna HTTP 400 com mensagem `"Request body must be valid JSON"`
- Nenhuma chamada a `console.log` — todo log usa `pino` com campo `invocationId`
- TypeScript compila sem erros com `strict: true`

**Dependências:** nenhuma

**Estimativa:** P (< 2h)

---

## TASK-002 — Geração de embedding via Azure OpenAI

**Descrição:** Chamar o endpoint de embeddings do Azure OpenAI para transformar o campo `question` em vetor `float[]`. Implementar retry com exponential backoff.

**Critérios de aceite:**
- Dado `question: "prazo de devolução"`, a função retorna um vetor `float[]` com dimensão igual ao modelo configurado (ex.: 1536 para `text-embedding-ada-002`)
- Se a chamada falhar com erro 429 ou 5xx, a função realiza até 3 retentativas com delays de 1s, 2s e 4s antes de lançar erro
- Erro de autenticação (401/403) NÃO é retentado — propaga imediatamente
- Log pino contém `{ model, inputTokens, durationMs }` em cada chamada bem-sucedida

**Dependências:** TASK-001

**Estimativa:** M (2–4h)

---

## TASK-003 — Busca top-5 chunks no Azure AI Search

**Descrição:** Usar o vetor gerado em TASK-002 para busca por similaridade de vetores no índice do Azure AI Search. Retornar até 5 chunks com metadados completos.

**Critérios de aceite:**
- A busca retorna no máximo 5 chunks ordenados por score decrescente
- Cada chunk retornado contém os campos: `id`, `content`, `source_document`, `data_vigencia`, `versao`
- Se o índice retornar 0 resultados, o handler retorna HTTP 200 com `answer: "Não encontrei informações sobre este tema na base de conhecimento."` e `source_document: []`
- Log pino contém `{ chunksReturned, topScore, durationMs }`

**Dependências:** TASK-002

**Estimativa:** M (2–4h)

---

## TASK-004 — Montagem do prompt com context budget (ADR-0002)

**Descrição:** Montar o prompt final respeitando o orçamento de tokens definido na ADR-0002: até 4.096 tokens para o system prompt e até 8.192 tokens para os chunks de contexto.

**Critérios de aceite:**
- Se os 5 chunks somados ultrapassam 8.192 tokens, os chunks de menor score são descartados até o total caber no budget
- O system prompt fixo nunca ultrapassa 4.096 tokens (validado por contagem com `tiktoken` ou estimativa de `length / 4`)
- Log pino registra `{ systemTokens, chunkTokens, chunksIncluded, chunksDiscarded }` a cada montagem
- O prompt montado nunca excede 12.288 tokens totais (4.096 + 8.192)

**Dependências:** TASK-003

**Estimativa:** M (2–4h)

---

## TASK-005 — Tratamento de documentos contraditórios por metadado de vigência (ADR-0003)

**Descrição:** Quando dois ou mais chunks recuperados provêm do mesmo `source_document` mas com `versao` ou `data_vigencia` diferentes (ex.: PROC-042 v1 e PROC-042 v2), manter apenas o chunk com `data_vigencia` mais recente.

**Critérios de aceite:**
- Dado dois chunks de `source_document: "PROC-042"` com `data_vigencia: "2023-03-01"` e `data_vigencia: "2023-11-01"`, apenas o de novembro é enviado ao modelo
- Log pino registra `{ event: "contradictory_docs_detected", kept: "...", discarded: "..." }` sempre que um conflito for resolvido
- Se `data_vigencia` estiver ausente em um dos chunks, o chunk com data presente tem precedência; se ambos ausentes, ambos são mantidos e o conflito é logado como `warn`
- Nenhuma alteração no conteúdo dos chunks — apenas filtragem

**Dependências:** TASK-003

**Estimativa:** M (2–4h)

---

## TASK-006 — Chamada ao modelo de completions e resposta final

**Descrição:** Enviar o prompt montado (TASK-004 + TASK-005) ao Azure OpenAI chat completions e retornar HTTP 200 com `{ answer, source_document }`.

**Critérios de aceite:**
- Resposta HTTP 200 com body `{ "answer": string, "source_document": string[] }` onde `source_document` lista os nomes únicos dos chunks efetivamente usados no prompt
- Retry com exponential backoff idêntico ao de TASK-002 (3 tentativas, 1s/2s/4s, não retentar 401/403)
- Se o modelo retornar resposta vazia ou recusar (finish_reason `content_filter`), retornar HTTP 200 com `answer: "Não foi possível gerar uma resposta para esta pergunta."` — nunca HTTP 5xx para recusa do modelo
- Log pino contém `{ completionTokens, promptTokens, finishReason, durationMs }`

**Dependências:** TASK-004, TASK-005

**Estimativa:** M (2–4h)

---

## TASK-007 — Testes de integração do endpoint completo

**Descrição:** Escrever testes de integração cobrindo os fluxos principais e os cenários de erro do endpoint, usando mocks dos serviços Azure.

**Critérios de aceite:**
- Teste: `POST /api/query` sem `question` → 400 com campo `details` populado
- Teste: `POST /api/query` com `question: ""` → 400
- Teste: `POST /api/query` com question válida e mocks de embedding + search + completions → 200 com `answer` e `source_document` não-vazios
- Teste: conflito de documentos (PROC-042 v1 e v2 no mesmo resultado de search) → apenas v2 no prompt, log `contradictory_docs_detected` emitido
- Teste: Azure OpenAI retorna 429 na 1ª e 2ª chamada, sucesso na 3ª → resposta 200 (retry funcionou)
- Cobertura de branches do `validator.ts` ≥ 100%

**Dependências:** TASK-001, TASK-002, TASK-003, TASK-004, TASK-005, TASK-006

**Estimativa:** G (> 4h)
