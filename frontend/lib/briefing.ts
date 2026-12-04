export const collectedEvidenceKinds = {
  healthTopics: "Health topic evidence",
  practiceLiterature: "Literature evidence",
  drugLabels: "Drug label reference",
} as const;

export type PackProvider = keyof typeof collectedEvidenceKinds;
export type CollectedPack = {
  collectedAt: string;
  sources: Record<PackProvider, {
    status: "available" | "empty" | "failed";
    citationIds: string[];
  }>;
};

export type Evidence = {
  id: string;
  kind: "Guideline evidence" | "Study record evidence" | "FDA evidence" | "CDC evidence" | typeof collectedEvidenceKinds[PackProvider];
  title: string;
  publisher: string;
  location: string;
  sourceDate: string;
  retrievedAt: string;
  url: string;
  fields: { label: string; value: string }[];
};

export type Trial = {
  id: string;
  name: string;
  population: string;
  phase?: string;
  phases?: string[];
  status: string;
  date: string | null;
  sponsor: string;
  collaborators: string[];
  results: string;
  locations: string;
  approvalId?: string;
  phaseNotApplicable?: boolean;
};

export type Organization = { name: string; roles: { trialId: string; role: string }[] };

export type ConditionScope = {
  conditionId: string;
  condition: string;
  population: "Adults 18+";
  careJurisdiction: "US";
  approvalJurisdiction: "US";
  trialGeography: "international";
  registryPolicyVersion: string;
  evidencePackVersion: string | null;
};

export const asthmaScope: ConditionScope = {
  conditionId: "asthma", condition: "Adult asthma", population: "Adults 18+",
  careJurisdiction: "US", approvalJurisdiction: "US", trialGeography: "international",
  registryPolicyVersion: "adult-asthma-1", evidencePackVersion: "nhlbi-2020-fda-1",
};

export function isRegistryLookup(scope: ConditionScope) {
  return scope.conditionId.startsWith("lookup-");
}

export type ConditionOption = { scope: ConditionScope; coverage: "pilot" | "live_sources" | "registry_only"; countyBurden: boolean };
export type ConditionResolution = { status: "matched" | "needs_confirmation" | "unresolved"; options: ConditionOption[] };

export const researchOperations = [
  "queryEmbedding", "guidelineSearch", "toolSelection", "phase3Search",
  "phase2Search", "unphasedSearch", "conditionSearch", "registryVersion", "countyEstimate",
  "healthTopics", "practiceLiterature", "drugLabels",
] as const;
export type ResearchOperation = (typeof researchOperations)[number];
export type ResearchOutcome = "available" | "empty" | "failed" | "skipped";

export type SourceCall = {
  operation: string;
  request: { method: "GET" | "POST"; endpoint: string; parameters: Record<string, unknown> };
  attempt: number;
  httpStatus: number | null;
  errorCode: string | null;
  willRetry: boolean;
  result: { values: Record<string, unknown>; citationIds: string[] } | null;
};

export type Brief = {
  scope: ConditionScope;
  generatedAt: string;
  snapshotDate: string;
  care: { text: string; citationId: string } | null;
  trials: Trial[];
  careNote?: string;
  careStatus?: "available" | "insufficient_evidence" | "unavailable";
  trialScope?: string;
  organizations?: Organization[];
  evidence: Record<string, Evidence>;
  additionalCare?: NonNullable<Brief["care"]>[];
  approval?: Brief["care"];
  collectedPack?: CollectedPack | null;
  burden?: {
    status: "not_requested" | "no_coverage" | "unavailable" | "available";
    reason?: string;
    location?: string;
    year?: number;
    prevalence?: number;
    lower95?: number;
    upper95?: number;
    evidence?: Evidence;
  };
  registry: "live" | "partial" | "no_matches" | "saved" | "empty" | "outage" | "fallback";
  activity?: {
    tool: string;
    selection: "model" | "default";
    arguments: { condition: string; population: string };
    candidates: number;
    registryProcessedAt: string | null;
    outcomes?: Partial<Record<ResearchOperation, ResearchOutcome>>;
    calls?: SourceCall[];
  };
};
export type Scenario = "saved" | "empty" | "outage" | "fallback" | "error";
export const runStages = ["guidelines", "prepare_trial_search", "trial_search", "community_burden", "validate_brief"] as const;
export type RunStage = typeof runStages[number];
export type Run = {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  stage: RunStage | null;
  estimatedSecondsRemaining: number | null;
  brief: Brief | null;
};

export function trialPhases(trial: Trial) {
  return trial.phases ?? (trial.phase ? [trial.phase] : []);
}

export function displayDate(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeZone: "America/Detroit",
  }).format(new Date(value.length === 10 ? value + "T12:00:00Z" : value));
}

export function displayTimestamp(value: string) {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: "short", timeZone: "America/Detroit",
  }).format(new Date(value)) + " ET";
}

export function isPersonalRequest(value: string) {
  return /\b(dos(?:e|es|age|ing)|puffs?|diagnos\w*|prescri\w*|my|me|patient|should i|for an individual|which (?:inhaler|drug|medication|treatment)|what (?:inhaler|drug|medication|treatment) should|\d+\s*(?:mg|mcg))\b/i.test(value);
}

export function readFollowUp(value: string) {
  const text = value.trim().replace(/[.?!]+$/, "");
  if (isPersonalRequest(text)) return { kind: "redirect" } as const;
  if (/^(?:clear|reset)(?: (?:the |all )?filters?)?$/i.test(text)) {
    return { kind: "clear" } as const;
  }
  const phase = /^(?:(?:show|list|filter to|keep) )?(?:only )?phase ([1-4])(?: trials?)?(?: only)?(?: please)?$/i.exec(text);
  return phase ? { kind: "phase", phase: phase[1] } as const : { kind: "unknown" } as const;
}

export function organizationsFor(trials: Trial[]) {
  const organizations = new Map<string, Organization>();
  for (const trial of trials) {
    const roles = [
      { name: trial.sponsor, role: "Lead sponsor" },
      ...trial.collaborators.map(name => ({ name, role: "Collaborator" })),
    ];
    for (const { name, role } of roles) {
      if (!name.trim()) continue;
      const key = name.trim().toLowerCase();
      const organization = organizations.get(key) ?? { name, roles: [] };
      if (!organization.roles.some(existing => existing.trialId === trial.id && existing.role === role)) {
        organization.roles.push({ trialId: trial.id, role });
      }
      organizations.set(key, organization);
    }
  }
  return [...organizations.values()];
}
