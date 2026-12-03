import type { ConditionResolution, ConditionScope, Run } from "./briefing";

export class BriefingRequestError extends Error {
  constructor(readonly status: number) {
    super("Briefing request failed");
  }
}

async function sendBriefingRequest<Result>(operation: object): Promise<Result> {
  const body = JSON.stringify(operation);
  // A repeated start carries the original request ID, including when the first reply was lost.
  for (let attempt = 0; attempt < 2; attempt++) {
    const response = await fetch("/api/briefing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    }).catch(() => null);
    if (response?.ok) return response.json() as Promise<Result>;
    const status = response?.status ?? 503;
    if (attempt === 1 || ![408, 500, 502, 503, 504].includes(status)) {
      throw new BriefingRequestError(status);
    }
    await new Promise(resolve => setTimeout(resolve, 350));
  }
  throw new BriefingRequestError(503);
}

export function findCondition(query: string) {
  return sendBriefingRequest<ConditionResolution>({ type: "resolve", query });
}

export function startBriefing(scope: ConditionScope, requestId: string, countyFips?: string) {
  return sendBriefingRequest<Run>({
    type: "start", scope, requestId, countyFips: countyFips || undefined,
  });
}

export function readBriefing(id: string) {
  return sendBriefingRequest<Run>({ type: "read", id });
}
