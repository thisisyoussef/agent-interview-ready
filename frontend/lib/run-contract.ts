import { z } from "zod";
import { asthmaScope, collectedEvidenceKinds, researchOperations, runStages, type PackProvider, type Run } from "./briefing";

export const runId = z.uuid();
export const scopeContract = z.object({
  conditionId: z.string().regex(/^[a-z][a-z0-9-]{0,63}$/),
  condition: z.string().min(1).max(180),
  population: z.literal("Adults 18+"),
  careJurisdiction: z.literal("US"),
  approvalJurisdiction: z.literal("US"),
  trialGeography: z.literal("international"),
  registryPolicyVersion: z.string(),
  evidencePackVersion: z.string().nullable(),
});
export const resolutionContract = z.object({
  status: z.enum(["matched", "needs_confirmation", "unresolved"]),
  options: z.array(z.object({
    scope: scopeContract,
    coverage: z.enum(["pilot", "live_sources", "registry_only"]),
    countyBurden: z.boolean(),
  })),
});
const timestamp = z.iso.datetime({ offset: true });
const source = z.object({
  id: z.string(),
  kind: z.enum(["Guideline evidence", "Study record evidence", "FDA evidence", "CDC evidence", ...Object.values(collectedEvidenceKinds)]),
  title: z.string(),
  publisher: z.string(),
  location: z.string(),
  sourceDate: z.string(),
  retrievedAt: timestamp,
  url: z.url({ protocol: /^https$/ }),
  fields: z.array(z.object({ label: z.string(), value: z.string() })),
});
const claim = z.object({ text: z.string(), citationId: z.string() });
const trial = z.object({
  id: z.string().regex(/^NCT\d{8}$/),
  name: z.string(),
  population: z.string(),
  phases: z.array(z.string()),
  status: z.string(),
  date: z.iso.date().nullable(),
  sponsor: z.string(),
  collaborators: z.array(z.string()),
  results: z.string(),
  locations: z.string(),
  phaseNotApplicable: z.boolean().optional(),
});
const sectionContract = z.object({
  standardOfCare: z.object({
    status: z.enum(["available", "insufficient_evidence", "unavailable"]),
    claims: z.array(claim),
    note: z.string(),
  }),
  emergingTreatments: z.object({
    status: z.enum(["live", "partial", "no_matches", "outage", "fallback"]),
    scope: z.string(),
    studies: z.array(trial),
  }),
  organizationsInvolved: z.object({
    status: z.enum(["available", "no_matches", "unavailable"]),
    organizations: z.array(z.object({
      name: z.string(),
      roles: z.array(z.object({ studyId: z.string(), role: z.enum(["Lead sponsor", "Collaborator"]) })),
    })),
  }),
  regulatoryEvidence: claim.nullable(),
  collectedEvidence: z.object({
    policyVersion: z.literal("public-sources-1"),
    collectedAt: timestamp,
    sources: z.record(z.enum(["healthTopics", "practiceLiterature", "drugLabels"]), z.object({
      status: z.enum(["available", "empty", "failed"]),
      citationIds: z.array(z.string()),
    })),
  }).nullish(),
  populationBurden: z.discriminatedUnion("status", [
    z.object({
      status: z.literal("available"),
      location: z.string(),
      year: z.number(),
      prevalence: z.number(),
      lower95: z.number(),
      upper95: z.number(),
      evidence: source,
    }),
    z.object({
      status: z.enum(["not_requested", "no_coverage", "unavailable"]),
      reason: z.string().nullable(),
    }),
  ]),
});
const sourceCall = z.object({
  operation: z.string(),
  request: z.object({
    method: z.enum(["GET", "POST"]),
    endpoint: z.string(),
    parameters: z.record(z.string(), z.json()),
  }),
  attempt: z.number().int().positive(),
  httpStatus: z.number().int().nullable(),
  errorCode: z.string().nullable(),
  willRetry: z.boolean(),
  result: z.object({ values: z.record(z.string(), z.json()), citationIds: z.array(z.string()) }).nullable(),
});

const run = z.object({
  id: runId,
  status: z.enum(["queued", "running", "completed", "failed"]),
  stage: z.enum(runStages).nullish(),
  estimatedSecondsRemaining: z.number().int().nonnegative().nullish(),
  brief: z.object({
    scope: scopeContract.default(asthmaScope),
    generatedAt: timestamp,
    snapshotDate: timestamp,
    sections: sectionContract,
    evidence: z.record(z.string(), source),
    activity: z.object({
      tool: z.string(),
      selection: z.enum(["model", "default"]),
      arguments: z.object({ condition: z.string(), population: z.string() }),
      candidates: z.number(),
      registryProcessedAt: z.string().nullable(),
      calls: z.array(sourceCall).optional(),
      outcomes: z.partialRecord(z.enum(researchOperations), z.enum(["available", "empty", "failed", "skipped"])).optional(),
    }),
  }).nullable(),
});

export function parseRun(payload: unknown): Run {
  const { id, status, stage, estimatedSecondsRemaining, brief } = run.parse(payload);
  if (status !== "completed" || !brief) return {
    id,
    status,
    stage: status === "running" ? stage ?? null : null,
    estimatedSecondsRemaining: status === "queued" || status === "running" ? estimatedSecondsRemaining ?? null : null,
    brief: null,
  };

  const { standardOfCare, emergingTreatments, organizationsInvolved, regulatoryEvidence, populationBurden, collectedEvidence } = brief.sections;
  const { evidence } = brief;
  function expectSource(sourceId: string, kind: z.infer<typeof source>["kind"]) {
    const item = evidence[sourceId];
    if (item?.id !== sourceId || item.kind !== kind) throw new Error("Briefing citation does not resolve");
  }
  for (const call of brief.activity.calls ?? []) {
    for (const id of call.result?.citationIds ?? []) {
      if (evidence[id]?.id !== id) throw new Error("Research call citation does not resolve");
    }
  }
  for (const entry of standardOfCare.claims) expectSource(entry.citationId, "Guideline evidence");
  for (const study of emergingTreatments.studies) expectSource(study.id, "Study record evidence");
  if (regulatoryEvidence) expectSource(regulatoryEvidence.citationId, "FDA evidence");
  if (populationBurden.status === "available") expectSource(populationBurden.evidence.id, "CDC evidence");
  if (collectedEvidence) {
    for (const provider of Object.keys(collectedEvidence.sources) as PackProvider[]) {
      const result = collectedEvidence.sources[provider];
      if ((result.status === "available") !== (result.citationIds.length > 0)) throw new Error("Collected source coverage does not match citations");
      for (const id of result.citationIds) expectSource(id, collectedEvidenceKinds[provider]);
    }
  }

  return {
    id,
    status,
    stage: null,
    estimatedSecondsRemaining: null,
    brief: {
      scope: brief.scope,
      generatedAt: brief.generatedAt,
      snapshotDate: brief.snapshotDate,
      care: standardOfCare.claims[0] ?? null,
      additionalCare: standardOfCare.claims.slice(1),
      careNote: standardOfCare.note,
      careStatus: standardOfCare.status,
      approval: regulatoryEvidence,
      collectedPack: collectedEvidence,
      registry: emergingTreatments.status,
      trialScope: emergingTreatments.scope,
      trials: emergingTreatments.studies,
      organizations: organizationsInvolved.organizations.map(({ name, roles }) => ({
        name, roles: roles.map(({ studyId, role }) => ({ trialId: studyId, role })),
      })),
      burden: populationBurden.status === "available" ? populationBurden : {
        status: populationBurden.status,
        reason: populationBurden.reason ?? undefined,
      },
      activity: brief.activity,
      evidence,
    },
  };
}
