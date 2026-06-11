import { app, HttpRequest, HttpResponseInit, InvocationContext } from "@azure/functions";
import pino from "pino";
import { validateQueryInput } from "./validator.js";

const logger = pino({ name: "query-handler" });

async function queryHandler(
  request: HttpRequest,
  context: InvocationContext
): Promise<HttpResponseInit> {
  const log = logger.child({ invocationId: context.invocationId });

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    log.warn("Failed to parse request body as JSON");
    return {
      status: 400,
      jsonBody: { error: "Request body must be valid JSON" },
    };
  }

  const parsed = validateQueryInput(body);
  if (!parsed.success) {
    log.warn({ issues: parsed.error.issues }, "Invalid input");
    return {
      status: 400,
      jsonBody: { error: "Validation failed", details: parsed.error.issues },
    };
  }

  log.info({ question: parsed.data.question }, "Query received");

  // TASK-002: generate embedding via Azure OpenAI
  // TASK-003: search top-5 chunks via Azure AI Search
  // TASK-004: build prompt respecting context budget (ADR-0002: 4K system + 8K chunks)
  // TASK-005: resolve contradictory docs by data_vigencia (ADR-0003)
  // TASK-006: call chat completions and return { answer, source_document }
  throw new Error("Not implemented — pending TASK-002 through TASK-006");
}

app.http("query", {
  methods: ["POST"],
  route: "query",
  handler: queryHandler,
});
