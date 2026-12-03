import { asthmaScope, displayDate, type Brief, type Evidence, type Trial } from "./briefing";

const retrievedAt = "2026-12-03T21:52:49Z";
const guidelineId = "nhlbi-2020-steps-3-4";
const approvalId = "fda-fasenra-1-1";

const guideline: Evidence = {
  id: guidelineId,
  kind: "Guideline evidence",
  title: "2020 Focused Updates to the Asthma Management Guidelines",
  publisher: "National Heart, Lung, and Blood Institute",
  location: "At-a-Glance Guide, p. 6 · Steps 3–4",
  sourceDate: "2020 edition",
  retrievedAt,
  url: "https://www.nhlbi.nih.gov/sites/default/files/publications/Asthma%20Clinicians%20At-a-Glance%20508_02-03-21.pdf#page=6",
  fields: [
    { label: "Applicable population", value: "Ages 12 and older with moderate to severe persistent asthma already taking low- or medium-dose inhaled corticosteroids. This brief covers the adult subset." },
    { label: "Guideline summary", value: "At steps 3–4 the guide prefers one inhaled corticosteroid–formoterol inhaler for daily maintenance and as-needed relief." },
  ],
};

const approval: Evidence = {
  id: approvalId,
  kind: "FDA evidence",
  title: "Fasenra (benralizumab)",
  publisher: "U.S. Food and Drug Administration",
  location: "Prescribing information · §1.1 Asthma",
  sourceDate: "May 2026 label revision",
  retrievedAt,
  url: "https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761070s023lbl.pdf#page=1",
  fields: [
    { label: "Jurisdiction", value: "United States" },
    { label: "Labeled indication", value: "Add-on maintenance treatment for severe asthma with an eosinophilic phenotype in adults and children aged six and older." },
  ],
};

const trials: Trial[] = [
  { id: "NCT07359846", name: "GB-0895", population: "Adults and adolescents 12+ with severe uncontrolled asthma", phase: "3", status: "Recruiting", date: "2026-11-17", sponsor: "Generate Biomedicines", collaborators: [], results: "No results posted", locations: "Multinational, including U.S. sites" },
  { id: "NCT06750289", name: "Benralizumab", population: "Adults with uncontrolled eosinophilic asthma", phase: "3", status: "Completed", date: "2026-10-16", sponsor: "AstraZeneca", collaborators: [], results: "No results posted", locations: "Multinational, including U.S. sites", approvalId },
  { id: "NCT07219173", name: "Brenipatide", population: "Adults with uncontrolled moderate to severe asthma", phase: "2", status: "Recruiting", date: "2026-11-24", sponsor: "Eli Lilly and Company", collaborators: [], results: "No results posted", locations: "Multinational, including U.S. sites" },
  { id: "NCT04129931", name: "Multiple interventions (PrecISE)", population: "Adults and adolescents 12+ with severe or exacerbation-prone asthma", phase: "2", status: "Completed", date: "2026-04-01", sponsor: "University of North Carolina, Chapel Hill", collaborators: ["National Heart, Lung, and Blood Institute (NHLBI)"], results: "Results posted", locations: "United States" },
];

function studyEvidence(trial: Trial): Evidence {
  return {
    id: trial.id, kind: "Study record evidence", title: trial.name,
    publisher: "ClinicalTrials.gov", location: trial.id,
    sourceDate: trial.date ? displayDate(trial.date) : "Unknown", retrievedAt,
    url: "https://clinicaltrials.gov/study/" + trial.id,
    fields: [
      { label: "Study population", value: trial.population },
      { label: "Phase", value: "Phase " + trial.phase },
      { label: "Registry status", value: trial.status },
      { label: "Results availability", value: trial.results },
      { label: "Study locations", value: trial.locations },
      { label: "Lead sponsor", value: trial.sponsor },
      ...trial.collaborators.map(value => ({ label: "Collaborator", value })),
    ],
  };
}

export function readEvidencePacket(registry: Brief["registry"]): Brief {
  const visible = registry === "saved" || registry === "fallback" ? trials : [];
  const sources = [guideline, ...visible.map(studyEvidence)];
  if (visible.some(trial => trial.approvalId === approval.id)) sources.push(approval);
  return {
    scope: asthmaScope,
    generatedAt: new Date().toISOString(),
    snapshotDate: retrievedAt,
    registry,
    trials: visible,
    evidence: Object.fromEntries(sources.map(source => [source.id, source])),
    care: {
      text: "For moderate to severe persistent asthma, U.S. guidance describes a single combination inhaler for daily control and symptom relief at steps 3–4.",
      citationId: guideline.id,
    },
  };
}
