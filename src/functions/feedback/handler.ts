import { app, HttpRequest, HttpResponseInit, InvocationContext } from "@azure/functions";
import { CosmosClient } from "@azure/cosmos";
import pino from "pino";
import { validateFeedbackInput } from "./validator.js";

const logger = pino({ name: "feedback-handler" });

// Cliente instanciado uma única vez no escopo do módulo — reaproveita a conexão
// entre invocações (anti-padrão corrigido: ver EX-3.2, achados 3 e 9).
const cosmosClient = new CosmosClient(process.env.COSMOS_CONNECTION_STRING ?? "");
const feedbackContainer = cosmosClient.database("novatech").container("feedbacks");

async function feedbackHandler(
  request: HttpRequest,
  context: InvocationContext
): Promise<HttpResponseInit> {
  const log = logger.child({ invocationId: context.invocationId });

  let rawBody: unknown;
  try {
    rawBody = await request.json();
  } catch {
    log.warn("Failed to parse request body as JSON");
    return {
      status: 400,
      jsonBody: { error: "Request body must be valid JSON" },
    };
  }

  const parsed = validateFeedbackInput(rawBody);
  if (!parsed.success) {
    log.warn(
      {
        issues: parsed.error.issues.map((i) => ({
          field: i.path.join(".") || "body",
          message: i.message,
        })),
      },
      "Invalid feedback input"
    );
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

  const input = parsed.data;

  const feedback = {
    queryId: input.queryId,
    rating: input.rating,
    comment: input.comment,
    attendantEmail: input.attendantEmail,
    timestamp: new Date().toISOString(),
  };

  // PII (attendantEmail) deliberadamente FORA do log — só campos não sensíveis.
  log.info(
    { queryId: feedback.queryId, rating: feedback.rating },
    "Feedback recebido"
  );

  try {
    const { resource } = await feedbackContainer.items.create(feedback);
    const feedbackId = resource?.id;

    log.info({ queryId: feedback.queryId, feedbackId }, "Feedback persisted");

    return {
      status: 201,
      jsonBody: { success: true, feedbackId },
    };
  } catch (err: unknown) {
    log.error({ err, queryId: feedback.queryId }, "Failed to persist feedback");
    return {
      status: 500,
      jsonBody: { error: "Internal server error" },
    };
  }
}

app.http("feedback", {
  methods: ["POST"],
  route: "feedback",
  handler: feedbackHandler,
});
