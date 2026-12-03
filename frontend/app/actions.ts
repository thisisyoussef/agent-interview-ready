"use server";

import { readEvidencePacket } from "../lib/evidence-packet";
import { isPersonalRequest, type Brief, type ConditionResolution, type ConditionScope, type Run, type Scenario } from "../lib/briefing";
import { parseRun, resolutionContract, runId, scopeContract } from "../lib/run-contract";

export async function generateAdultAsthmaBrief(scenario: Scenario): Promise<Brief | null> {
  switch (scenario) {
    case "saved":
    case "empty":
    case "outage":
    case "fallback":
      return readEvidencePacket(scenario);
    default:
      return null;
  }
}

function apiUrl(path: string) {
  return (process.env.BRIEFING_API_URL ?? "http://127.0.0.1:8765").replace(/\/$/, "") + path;
}

export async function findCondition(query: string): Promise<ConditionResolution> {
  if (typeof query !== "string" || query.length > 180 || isPersonalRequest(query)) {
    return { status: "unresolved", options: [] };
  }
  const response = await fetch(apiUrl("/conditions?" + new URLSearchParams({ q: query })), {
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not resolve the condition");
  return resolutionContract.parse(await response.json());
}

export async function startBriefing(scope: ConditionScope, requestId: string, countyFips?: string): Promise<Run> {
  const { conditionId, population, careJurisdiction, approvalJurisdiction, trialGeography } = scopeContract.parse(scope);
  runId.parse(requestId);
  if (countyFips && !/^\d{5}$/.test(countyFips)) throw new Error("Invalid county FIPS");
  const response = await fetch(apiUrl("/runs"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conditionId, population, careJurisdiction, approvalJurisdiction, trialGeography, requestId, countyFips: countyFips || undefined }),
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not queue the briefing");
  return parseRun(await response.json());
}

export async function readBriefing(id: string): Promise<Run> {
  runId.parse(id);
  const response = await fetch(apiUrl("/runs/" + id), {
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not read the briefing");
  return parseRun(await response.json());
}
