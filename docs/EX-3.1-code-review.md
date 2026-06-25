# EX-3.1 — Code Review: `src/services/response-validator.ts`

> Revisor: Clayton · Data: 2026-06-25
> Alvo: harness de validação de structured output do assistente NovaTech
> Referências: ADR-0003 (documentos contraditórios), guardrails do Cenário 1/2, Anexo C

## Princípio que guia esta revisão: prompt ≠ código

Os guardrails do NovaTech poderiam viver em dois lugares, com naturezas opostas:

| Local | Natureza | Garantia |
|-------|----------|----------|
| **No PROMPT** ("nunca diga que carga perigosa pode ser devolvida") | **Probabilística** | O modelo *tende* a obedecer, mas pode ignorar a instrução sob paráfrase, contexto longo, jailbreak ou simplesmente por amostragem. Não há garantia. |
| **No CÓDIGO** (`validateAndGuard`) | **Determinística** | A função **sempre executa** sobre 100% das respostas, com o mesmo resultado para a mesma entrada. É auditável e testável. |

Por isso a regra de segurança de carga perigosa foi materializada como código (Guardrail 2). Esta revisão trata, portanto, da **qualidade do guardrail determinístico** — porque um guardrail determinístico *com lógica incompleta* falha de forma determinística também.

---

## Verificação prévia — Guardrail 1 / `.strict()` (SEM problema)

A hipótese inicial era: *"o schema Zod aceita campos extras? Se não usou `.strict()`, um campo como `debug_info` passaria sem aviso."*

**Verificado: não é um problema.** O schema **já usa `.strict()`**:

```ts
export const ResponseSchema = z
  .object({ answer: ..., source_document: ..., confidence_score: ... })
  .strict();
```

Um payload com `debug_info` (ou qualquer chave não declarada) é **rejeitado** no `safeParse`, cai no log de falha de schema e retorna `SAFE_FALLBACK`. Confirmado conceitualmente:

```ts
ResponseSchema.safeParse({
  answer: "ok", source_document: "doc-1", confidence_score: 0.9,
  debug_info: "vazou",
}).success; // => false  (Unrecognized key "debug_info")
```

Mantido como está. Nenhuma correção necessária.

> Nota de determinismo: este também é um exemplo de guardrail movido do prompt ("não inclua campos extras", probabilístico) para o código (`.strict()`, determinístico).

---

## Problema 1 — Detecção do Guardrail 2 é estreita demais (falsos negativos perigosos)

### Descrição
A versão original detectava o gatilho com dois regex literais:

```ts
const DANGEROUS_CARGO_PATTERN = /carga\s+perigosa/i;
const RETURN_PATTERN = /devolu[çc][ãa]o/i;
```

Eles só disparam para as expressões exatas **"carga perigosa"** e **"devolução"**. Sinônimos corriqueiros do domínio logístico **não** são cobertos:

- Carga: *mercadoria perigosa*, *produto perigoso*, *material perigoso*, *substância perigosa*, *item perigoso*, *artigo perigoso*.
- Devolução: *devolver*, *retornar*, *estorno*, *reenvio*, *restituição*.

### Por que é um problema no contexto do NovaTech
Este é o **pior tipo de falha de guardrail**: um **falso negativo**. Se o modelo responder

> "Sim, **mercadoria perigosa** pode ser **devolvida** normalmente."

nenhum dos dois regex originais casa → o Guardrail 2 **nem chega a ser avaliado** → a resposta **errada e perigosa passa direto** para o usuário. O guardrail dá uma falsa sensação de segurança: parece proteger, mas só protege contra uma forma de escrever a frase. Como a regra de carga perigosa foi a principal regra de segurança identificada no Cenário 1, um buraco aqui é crítico.

### Correção aplicada
Os padrões foram generalizados para cobrir sinônimos e flexões (singular/plural, gênero, com/sem acento):

```ts
const DANGEROUS_CARGO_PATTERN =
  /\b(carga|mercadoria|produto|material|subst[âa]ncia|item|itens|artigo)s?\s+perigos[oa]s?\b/i;
const RETURN_PATTERN = /\b(devolu[çc][ãa]o|devolv|retorn|estorn|reenvi|restitu)/i;
```

- `perigos[oa]s?` → perigoso / perigosa / perigosos / perigosas.
- O `\b` inicial evita falso positivo em palavras como *des**carga***.
- Os radicais (`devolv`, `retorn`, `estorn`...) capturam todas as flexões verbais.

### Prompt × código
No **prompt**, instruir "considere todos os sinônimos de carga perigosa" seria **probabilístico** — o modelo decidiria, caso a caso, o que conta como sinônimo. No **código**, a lista de sinônimos é **determinística e explícita**: ou o termo está no padrão, ou não está, e isso é igual em toda execução e coberto por testes.

---

## Problema 2 — Padrão de negativa não casa o termo canônico "inelegível" (falsos positivos)

### Descrição
A verificação da negativa explícita usava:

```ts
const NEGATION_PATTERN = /\b(n[ãa]o|inelegiv?[ei]l|n[ãa]o\s+[ée]\s+eleg[ií]vel)\b/i;
```

A alternativa `inelegiv?[ei]l` casa **"inelegivel"** (sem acento), mas **não** casa **"inelegível"** — a grafia correta em português. O `i` literal de `inelegi` não casa o `í` acentuado, então a forma canônica escapa do padrão.

### Por que é um problema no contexto do NovaTech
Aqui a falha é o oposto do Problema 1: um **falso positivo de bloqueio**. Considere uma resposta **correta**:

> "Carga perigosa é **inelegível** para devolução."

O Guardrail 2 detecta carga perigosa ✅ e devolução ✅, depois procura a negativa. Como "inelegível" (com acento) não casa e não há "não", o guardrail **conclui que falta negativa e BLOQUEIA** uma resposta que estava certa → o usuário recebe o `SAFE_FALLBACK` ("contate o supervisor") sem necessidade. Isso degrada a confiança no assistente e empurra carga para o supervisor humano justamente nos casos que o sistema deveria resolver sozinho.

### Correção aplicada
A alternativa passou a aceitar a forma acentuada e outros termos de negativa do domínio:

```ts
const NEGATION_PATTERN =
  /\b(n[ãa]o|ineleg[íi]vel|proibid[oa]|vetad[oa]|recusad[oa]|n[ãa]o\s+[ée]\s+eleg[ií]vel)\b/i;
```

- `ineleg[íi]vel` → casa **inelegível** *e* **inelegivel**.
- Adicionados `proibido(a)`, `vetado(a)`, `recusado(a)` como formas equivalentes de negar elegibilidade.

### Prompt × código
No **prompt**, "garanta que respostas sobre carga perigosa sejam sempre negativas" é **probabilístico** — o modelo pode formular a negativa de mil maneiras e ainda assim escapar de qualquer checagem mental. No **código**, a definição de "o que conta como negativa explícita" é **determinística**: o conjunto de formas aceitas é fixo, versionado e testável. Corrigir o conjunto corrige o comportamento de todas as respostas futuras de uma vez.

---

## Resumo

| # | Problema | Tipo de falha | Risco | Status |
|---|----------|---------------|-------|--------|
| — | `.strict()` ausente | (hipótese) | — | ✅ Já presente; sem ação |
| 1 | Detecção de carga/devolução estreita | Falso negativo | Resposta perigosa passa | ✅ Corrigido |
| 2 | Negativa não casa "inelegível" | Falso positivo | Resposta correta bloqueada | ✅ Corrigido |

**Recomendação de follow-up:** adicionar `tests/response-validator.test.ts` cobrindo (a) `debug_info` rejeitado pelo `.strict()`, (b) "mercadoria perigosa devolvida" → bloqueado, (c) "carga perigosa é inelegível para devolução" → aprovado. Testes transformam estes guardrails determinísticos em uma rede de regressão permanente.
