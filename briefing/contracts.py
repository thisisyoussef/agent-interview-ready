from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, computed_field, model_validator

LOOKUP_POLICY = "adult-registry-lookup-1"
COLLECTED_SOURCE_KINDS = {
    "healthTopics": "Health topic evidence",
    "practiceLiterature": "Literature evidence",
    "drugLabels": "Drug label reference",
}

PackProvider = Literal["healthTopics", "practiceLiterature", "drugLabels"]


class EvidenceField(BaseModel):
    label: str
    value: str


class Evidence(BaseModel):
    id: str
    kind: Literal[
        "Guideline evidence", "Study record evidence", "FDA evidence", "CDC evidence",
        "Health topic evidence", "Literature evidence", "Drug label reference",
    ]
    title: str
    publisher: str
    location: str
    sourceDate: str
    retrievedAt: datetime
    url: str
    fields: list[EvidenceField]


class CareClaim(BaseModel):
    text: str
    citationId: str


class Trial(BaseModel):
    id: str = Field(pattern=r"^NCT\d{8}$")
    name: str
    population: str
    phases: list[str]
    status: str
    date: date | None
    sponsor: str
    collaborators: list[str]
    results: str
    locations: str
    phaseNotApplicable: bool = False


class ConditionScope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    conditionId: str
    condition: str
    population: Literal["Adults 18+"] = "Adults 18+"
    careJurisdiction: Literal["US"] = "US"
    approvalJurisdiction: Literal["US"] = "US"
    trialGeography: Literal["international"] = "international"
    registryPolicyVersion: str
    evidencePackVersion: str | None = None

    @property
    def registry_key(self) -> str:
        return "|".join((
            self.conditionId, self.population, self.careJurisdiction, self.approvalJurisdiction,
            self.trialGeography, self.registryPolicyVersion,
        ))


ASTHMA_SCOPE = ConditionScope(
    conditionId="asthma", condition="Adult asthma",
    registryPolicyVersion="adult-asthma-1", evidencePackVersion="nhlbi-2020-fda-1",
)


class ConditionOption(BaseModel):
    scope: ConditionScope
    coverage: Literal["pilot", "live_sources"]
    countyBurden: bool


class ConditionResolution(BaseModel):
    status: Literal["matched", "needs_confirmation", "unresolved"]
    options: list[ConditionOption]


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: str = Field(min_length=1, max_length=240)
    population: Literal["adult-inclusive"]


OperationOutcome = Literal["available", "empty", "failed", "skipped"]
Operation = Literal[
    "queryEmbedding", "guidelineSearch",  # Historical activity on saved runs.
    "toolSelection", "phase3Search",
    "phase2Search", "unphasedSearch", "conditionSearch", "registryVersion", "countyEstimate",
    "healthTopics", "practiceLiterature", "drugLabels",
]


class SourceCoverage(BaseModel):
    status: Literal["available", "empty", "failed"]
    citationIds: list[str]


class CollectedPack(BaseModel):
    policyVersion: Literal["public-sources-1"] = "public-sources-1"
    collectedAt: datetime
    sources: dict[PackProvider, SourceCoverage]

    @model_validator(mode="after")
    def validate_coverage(self):
        if self.sources.keys() != COLLECTED_SOURCE_KINDS.keys():
            raise ValueError("Missing collected source outcome")
        for result in self.sources.values():
            if bool(result.citationIds) != (result.status == "available"):
                raise ValueError("Collected source outcome differs from its citations")
        return self


class RegistryResult(BaseModel):
    trials: list[Trial]
    retrievedAt: datetime
    registryProcessedAt: str | None = None
    mode: Literal["live", "partial", "unavailable", "saved"]
    candidates: int = 0
    outcomes: dict[Operation, OperationOutcome] = Field(default_factory=dict)


class SourceRequest(BaseModel):
    method: Literal["GET", "POST"]
    endpoint: str
    parameters: dict[str, JsonValue]


class SourceResult(BaseModel):
    values: dict[str, JsonValue] = Field(default_factory=dict)
    citationIds: list[str] = Field(default_factory=list)


class SourceCall(BaseModel):
    operation: str
    request: SourceRequest
    attempt: int
    httpStatus: int | None = None
    errorCode: str | None = None
    willRetry: bool = False
    result: SourceResult | None = None


class ResearchActivity(BaseModel):
    tool: Literal["search_clinical_trials"]
    selection: Literal["model", "default"]
    arguments: SearchArgs
    candidates: int
    registryProcessedAt: str | None
    outcomes: dict[Operation, OperationOutcome] = Field(default_factory=dict)
    calls: list[SourceCall] = Field(default_factory=list)


class Burden(BaseModel):
    status: Literal["not_requested", "no_coverage", "unavailable", "available"]
    reason: str | None = None
    fips: str | None = None
    location: str | None = None
    year: int | None = None
    prevalence: float | None = None
    lower95: float | None = None
    upper95: float | None = None
    evidence: Evidence | None = None


class OrganizationRole(BaseModel):
    studyId: str
    role: Literal["Lead sponsor", "Collaborator"]


class Organization(BaseModel):
    name: str
    roles: list[OrganizationRole] = Field(default_factory=list)


class CareSection(BaseModel):
    status: Literal["available", "insufficient_evidence", "unavailable"]
    claims: list[CareClaim]
    note: str


class PipelineSection(BaseModel):
    status: Literal["live", "partial", "no_matches", "outage", "fallback"]
    scope: str
    studies: list[Trial]


class OrganizationsSection(BaseModel):
    status: Literal["available", "no_matches", "unavailable"]
    organizations: list[Organization]


class Sections(BaseModel):
    standardOfCare: CareSection
    emergingTreatments: PipelineSection
    organizationsInvolved: OrganizationsSection
    regulatoryEvidence: CareClaim | None
    populationBurden: Burden
    collectedEvidence: CollectedPack | None


class Brief(BaseModel):
    condition: str = "Adult asthma"
    scope: ConditionScope = ASTHMA_SCOPE
    careNote: str | None = None
    population: Literal["Adults 18+"] = "Adults 18+"
    careJurisdiction: Literal["US"] = "US"
    generatedAt: datetime
    snapshotDate: datetime
    care: CareClaim | None
    additionalCare: list[CareClaim]
    approval: CareClaim | None = None
    trials: list[Trial]
    evidence: dict[str, Evidence]
    collectedPack: CollectedPack | None = None
    registry: Literal["live", "partial", "no_matches", "outage", "fallback"]
    activity: ResearchActivity
    burden: Burden = Field(default_factory=lambda: Burden(status="not_requested"))

    @computed_field
    @property
    def sections(self) -> Sections:
        organizations: dict[str, Organization] = {}
        for trial in self.trials:
            roles = [(trial.sponsor, "Lead sponsor"), *((name, "Collaborator") for name in trial.collaborators)]
            for name, role in roles:
                if not name.strip():
                    continue
                key = name.strip().casefold()
                organization = organizations.setdefault(key, Organization(name=name))
                entry = OrganizationRole(studyId=trial.id, role=role)
                if entry not in organization.roles:
                    organization.roles.append(entry)
        claims = [self.care, *self.additionalCare] if self.care else self.additionalCare
        guideline_outcome = self.activity.outcomes.get("guidelineSearch")
        has_guideline_coverage = self.scope.evidencePackVersion is not None
        trial_scope = (
            "International interventional studies with adult eligibility across all phases"
            if self.scope.registryPolicyVersion == LOOKUP_POLICY else "Includes international studies"
        )
        return Sections(
            standardOfCare=CareSection(
                status="available" if claims else "insufficient_evidence"
                if not has_guideline_coverage or guideline_outcome not in {"failed", "skipped"} else "unavailable",
                claims=claims,
                note=self.careNote or (
                    "Dated guideline summaries reviewed for this briefing scope." if claims else
                    "Scopeleaf has no reviewed guideline summary for this condition and population." if not has_guideline_coverage else
                    "The guideline lookup was unavailable when this brief was created."
                    if guideline_outcome in {"failed", "skipped"} else
                    "No reviewed guideline summaries are available for this run."
                ),
            ),
            emergingTreatments=PipelineSection(status=self.registry, scope=trial_scope, studies=self.trials),
            organizationsInvolved=OrganizationsSection(
                status="unavailable" if self.registry == "outage" else "available" if organizations else "no_matches",
                organizations=list(organizations.values()),
            ),
            regulatoryEvidence=self.approval,
            populationBurden=self.burden,
            collectedEvidence=self.collectedPack,
        )

    @model_validator(mode="after")
    def validate_citations(self):
        if (self.condition, self.population, self.careJurisdiction) != (
            self.scope.condition, self.scope.population, self.scope.careJurisdiction
        ):
            raise ValueError("Briefing metadata does not match its condition scope")

        def require(evidence_id: str, kind: str):
            source = self.evidence.get(evidence_id)
            if source is None or source.id != evidence_id or source.kind != kind:
                raise ValueError(f"Missing {kind} for {evidence_id}")

        for claim in ([self.care] if self.care else []) + self.additionalCare:
            require(claim.citationId, "Guideline evidence")
        if self.approval:
            require(self.approval.citationId, "FDA evidence")
        for trial in self.trials:
            require(trial.id, "Study record evidence")
        if self.burden.evidence:
            require(self.burden.evidence.id, "CDC evidence")
        if self.collectedPack:
            for provider, result in self.collectedPack.sources.items():
                for evidence_id in result.citationIds:
                    require(evidence_id, COLLECTED_SOURCE_KINDS[provider])
        for call in self.activity.calls:
            if call.result:
                for evidence_id in call.result.citationIds:
                    if evidence_id not in self.evidence or self.evidence[evidence_id].id != evidence_id:
                        raise ValueError(f"Missing call evidence for {evidence_id}")
        return self


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: str | None = Field(default=None, min_length=1, max_length=180)
    conditionId: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{0,63}$")
    population: Literal["Adults 18+"] = "Adults 18+"
    careJurisdiction: Literal["US"] = "US"
    approvalJurisdiction: Literal["US"] = "US"
    trialGeography: Literal["international"] = "international"
    countyFips: str | None = Field(default=None, pattern=r"^[0-9]{5}$")
    requestId: UUID | None = None


RunStage = Literal["guidelines", "prepare_trial_search", "trial_search", "community_burden", "validate_brief"]


class RunView(BaseModel):
    id: str
    status: Literal["queued", "running", "completed", "failed"]
    brief: Brief | None = None
    stage: RunStage | None = None
    estimatedSecondsRemaining: int | None = Field(default=None, ge=0)
