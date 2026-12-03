"use server";

import { readEvidencePacket } from "../lib/evidence-packet";
import { isPersonalRequest, isRegistryLookup, type Brief, type ConditionResolution, type ConditionScope, type Run, type Scenario } from "../lib/briefing";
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

function apiHeaders() {
  const headers = new Headers({ "Content-Type": "application/json" });
  const token = process.env.BRIEFING_API_TOKEN;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return headers;
}

export async function findCondition(query: string): Promise<ConditionResolution> {
  if (typeof query !== "string" || query.length > 180 || isPersonalRequest(query)) {
    return { status: "unresolved", options: [] };
  }
  const response = await fetch(apiUrl("/conditions?" + new URLSearchParams({ q: query })), {
    headers: apiHeaders(),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not resolve the condition", { cause: response.status });
  return resolutionContract.parse(await response.json());
}

export async function startBriefing(scope: ConditionScope, requestId: string, countyFips?: string): Promise<Run> {
  const validated = scopeContract.parse(scope);
  const { conditionId, condition, population, careJurisdiction, approvalJurisdiction, trialGeography } = validated;
  runId.parse(requestId);
  if (countyFips && !/^\d{5}$/.test(countyFips)) throw new Error("Invalid county FIPS");
  const response = await fetch(apiUrl("/runs"), {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify({
      conditionId, condition: isRegistryLookup(validated) ? condition : undefined,
      population, careJurisdiction, approvalJurisdiction, trialGeography, requestId, countyFips: countyFips || undefined,
    }),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not queue the briefing", { cause: response.status });
  return parseRun(await response.json());
}

export async function readBriefing(id: string): Promise<Run> {
  runId.parse(id);
  const response = await fetch(apiUrl("/runs/" + id), {
    headers: apiHeaders(),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error("Could not read the briefing", { cause: response.status });
  return parseRun(await response.json());
}
