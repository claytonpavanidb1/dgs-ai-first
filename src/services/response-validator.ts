import { z } from "zod";
import pino from "pino";

const logger = pino({ name: "response-validator" });

/**
 * Schema de structured output do assistente NovaTech.
 *
 * - `.strict()` rejeita qualquer campo extra retornado pelo modelo (defesa contra
 *   alucinação de estrutura / injeção de campos).
 * - `source_document` obrigatório e não vazio é o Guardrail 1: nenhuma resposta
 *   pode ser entregue sem citar a fonte (ver ADR-0003 — documentos contraditórios).
 */
export const ResponseSchema = z
  .object({
    answer: z.string().min(1, "answer must be a non-empty string"),
    source_document: z.string().min(1, "source_document is required (guardrail 1)"),
    confidence_score: z.number().min(0).max(1),
  })
  .strict();

export type ValidatedResponse = z.infer<typeof ResponseSchema>;

/**
 * Resposta segura retornada sempre que qualquer etapa de validação ou guardrail falha.
 * Direciona o usuário ao supervisor em vez de arriscar uma resposta incorreta.
 */
export const SAFE_FALLBACK: ValidatedResponse = {
  answer: "Não foi possível processar sua solicitação. Por favor, contate o supervisor.",
  source_document: "sistema",
  confidence_score: 0,
};

/**
 * Guardrail 2 — Regra de segurança de carga perigosa (identificada no Cenário 1).
 *
 * Detecta se a resposta trata simultaneamente de carga perigosa E devolução.
 * Nesse contexto a política exige uma negativa explícita: carga perigosa NÃO é
 * elegível para devolução.
 *
 * Cobertura de sinônimos (ver EX-3.1 — code review):
 *  - Carga: carga / mercadoria / produto / material / substância / item(ns) / artigo,
 *    combinados com perigoso(a/os/as).
 *  - Devolução: devolução / devolver / retornar / estorno / reenvio / restituição.
 *  - Negativa: não/nao, inelegível/inelegivel (com e sem acento), proibido, vetado,
 *    recusado, "não é elegível".
 *
 * Determinismo: no PROMPT esta regra seria probabilística (o modelo pode ignorá-la);
 * aqui no CÓDIGO ela é determinística — sempre executa sobre toda resposta.
 */
const DANGEROUS_CARGO_PATTERN =
  /\b(carga|mercadoria|produto|material|subst[âa]ncia|item|itens|artigo)s?\s+perigos[oa]s?\b/i;
const RETURN_PATTERN = /\b(devolu[çc][ãa]o|devolv|retorn|estorn|reenvi|restitu)/i;
const NEGATION_PATTERN =
  /\b(n[ãa]o|ineleg[íi]vel|proibid[oa]|vetad[oa]|recusad[oa]|n[ãa]o\s+[ée]\s+eleg[ií]vel)\b/i;

/**
 * Valida e aplica os guardrails sobre a resposta bruta do modelo.
 *
 * Ordem de execução:
 *  1. safeParse Zod (estrutura + tipos + `.strict()`).
 *  2. Guardrail 1: `source_document` preenchido.
 *  3. Guardrail 2: carga perigosa + devolução exige negativa explícita.
 *
 * Qualquer falha registra o motivo via pino e retorna {@link SAFE_FALLBACK}.
 */
export function validateAndGuard(rawResponse: unknown): ValidatedResponse {
  // 1. Validação estrutural
  const parsed = ResponseSchema.safeParse(rawResponse);
  if (!parsed.success) {
    logger.warn({ issues: parsed.error.issues }, "Schema validation failed — returning safe fallback");
    return SAFE_FALLBACK;
  }

  const response = parsed.data;

  // 2. Guardrail 1 — fonte obrigatória
  // (.min(1) já garante isso no schema; checagem explícita protege contra strings só com espaços)
  if (response.source_document.trim().length === 0) {
    logger.warn("Guardrail 1 failed — empty source_document — returning safe fallback");
    return SAFE_FALLBACK;
  }

  // 3. Guardrail 2 — carga perigosa + devolução exige negativa explícita
  const mentionsDangerousCargo = DANGEROUS_CARGO_PATTERN.test(response.answer);
  const mentionsReturn = RETURN_PATTERN.test(response.answer);
  if (mentionsDangerousCargo && mentionsReturn) {
    if (!NEGATION_PATTERN.test(response.answer)) {
      logger.warn(
        { answer: response.answer },
        "Guardrail 2 failed — dangerous cargo + return without explicit negation — blocking response",
      );
      return SAFE_FALLBACK;
    }
  }

  // Passou em todas as validações
  return response;
}
