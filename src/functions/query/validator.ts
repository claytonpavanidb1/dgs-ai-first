import { z } from "zod";

export const QueryInputSchema = z.object({
  question: z.string().min(1, "question must be a non-empty string"),
});

export const QueryOutputSchema = z.object({
  answer: z.string(),
  source_document: z.array(z.string()),
});

export type QueryInput = z.infer<typeof QueryInputSchema>;
export type QueryOutput = z.infer<typeof QueryOutputSchema>;

export function validateQueryInput(body: unknown): z.SafeParseReturnType<unknown, QueryInput> {
  return QueryInputSchema.safeParse(body);
}
