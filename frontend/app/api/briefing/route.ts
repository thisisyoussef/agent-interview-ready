import { z } from "zod";
import { findCondition, readBriefing, startBriefing } from "../../actions";
import { runId, scopeContract } from "../../../lib/run-contract";

const operation = z.discriminatedUnion("type", [
  z.object({ type: z.literal("resolve"), query: z.string().max(180) }),
  z.object({
    type: z.literal("start"),
    scope: scopeContract,
    requestId: runId,
    countyFips: z.string().regex(/^\d{5}$/).optional(),
  }),
  z.object({ type: z.literal("read"), id: runId }),
]);

export async function POST(request: Request) {
  if (request.headers.get("content-type")?.split(";")[0] !== "application/json") {
    return new Response(null, { status: 415 });
  }
  const parsed = operation.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return new Response(null, { status: 400 });

  try {
    const input = parsed.data;
    switch (input.type) {
      case "resolve":
        return Response.json(await findCondition(input.query));
      case "start":
        return Response.json(await startBriefing(input.scope, input.requestId, input.countyFips));
      case "read":
        return Response.json(await readBriefing(input.id));
    }
  } catch (error) {
    const status = error instanceof Error ? error.cause : undefined;
    if (status === 404 || status === 409 || status === 422 || status === 429) {
      return new Response(null, { status });
    }
    return new Response(null, { status: 503 });
  }
}
