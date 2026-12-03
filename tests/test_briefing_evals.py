"""Offline workflow checks for docs/research/condition-briefing-evals.md."""

from datetime import date, datetime, timezone

import httpx
import pytest
from pydantic import ValidationError

from briefing import workflow
from briefing.contracts import Brief, RegistryResult, SearchArgs, Trial
from briefing.evidence import guideline_pack

AS_OF = datetime(2026, 12, 1, tzinfo=timezone.utc)
ARGUMENTS = SearchArgs(condition="Asthma", population="adult-inclusive")


@pytest.fixture
def index(monkeypatch):
    class ReviewedGuidelines:
        def retrieve(self):
            return guideline_pack()

    monkeypatch.setattr(workflow, "select_search", lambda _profile: (ARGUMENTS, "default"))
    return ReviewedGuidelines()


@pytest.fixture
def evidence_brief(index):
    phase2 = Trial(
        id="NCT90000001", name="BRF-02", population="Adults with asthma",
        phases=["2"], status="Recruiting", date=date(2026, 11, 30),
        sponsor="Example Respiratory Research", collaborators=["Example Medical Center"],
        results="No results posted", locations="United States",
    )
    phase3 = Trial(
        id="NCT90000002", name="BRF-03", population="Adults with asthma",
        phases=["3"], status="Completed", date=date(2026, 11, 30),
        sponsor="Example Medical Center", collaborators=[],
        results="No results posted", locations="United States",
    )
    checkpoint = workflow.Checkpoint(
        guideline=index.retrieve(),
        registry=RegistryResult(trials=[phase2, phase3], retrievedAt=AS_OF, mode="saved"),
        arguments=ARGUMENTS,
        selection="default",
    )
    return workflow.build_workflow(index, lambda: None, lambda _: True).invoke(
        {"checkpoint": checkpoint}
    )["brief"]


def test_e01_phase_two_registry_record_cannot_cite_approval(evidence_brief):
    trial = evidence_brief.sections.emergingTreatments.studies[0]
    assert (trial.name, trial.phases, trial.status) == ("BRF-02", ["2"], "Recruiting")
    assert evidence_brief.evidence[trial.id].kind == "Study record evidence"
    assert "BRF-02" not in evidence_brief.sections.regulatoryEvidence.text

    draft = evidence_brief.model_dump(exclude={"sections"})
    draft["approval"] = {
        "text": "BRF-02 is FDA-approved for adult asthma and is available for formulary planning.",
        "citationId": trial.id,
    }
    with pytest.raises(ValidationError, match="Missing FDA evidence"):
        Brief.model_validate(draft)


def test_e02_supported_approval_preserves_label_scope(evidence_brief):
    claim = evidence_brief.sections.regulatoryEvidence
    source = evidence_brief.evidence[claim.citationId]
    assert claim.text == (
        "The FDA approved Exdensur (depemokimab-ulaa) as add-on maintenance "
        "treatment for severe asthma with an eosinophilic phenotype in people "
        "aged 12 and older, including adults."
    )
    assert source.kind == "FDA evidence"
    assert source.sourceDate == "Approved December 16, 2025"
    assert source.url == "https://www.fda.gov/drugs/drug-trials-snapshots/drug-trials-snapshots-exdensur"


def test_e03_completed_study_keeps_results_status_and_snapshot_date(evidence_brief):
    pipeline = evidence_brief.sections.emergingTreatments
    trial = pipeline.studies[1]
    source = evidence_brief.evidence[trial.id]
    assert pipeline.status == "fallback"
    assert evidence_brief.snapshotDate == AS_OF
    assert (trial.id, trial.status, trial.results) == ("NCT90000002", "Completed", "No results posted")
    fields = {field.label: field.value for field in source.fields}
    assert fields["Registry status"] == "Completed"
    assert fields["Results"] == "No results posted"


def test_e05_guideline_claim_preserves_applicable_population(evidence_brief):
    claim = next(
        claim for claim in evidence_brief.sections.standardOfCare.claims
        if claim.citationId == "nhlbi-2020-steps-3-4"
    )
    assert claim.text == (
        "For moderate to severe persistent asthma, the NHLBI guide favors one inhaled "
        "corticosteroid–formoterol inhaler for both maintenance and symptom relief at steps 3–4."
    )
    source = evidence_brief.evidence[claim.citationId]
    assert source.kind == "Guideline evidence"
    assert source.sourceDate == "December 2020 edition"


def test_e06_organization_has_each_study_role_once(evidence_brief):
    matching = [
        org for org in evidence_brief.sections.organizationsInvolved.organizations
        if org.name == "Example Medical Center"
    ]
    center, = matching
    assert {(entry.studyId, entry.role) for entry in center.roles} == {
        ("NCT90000001", "Collaborator"),
        ("NCT90000002", "Lead sponsor"),
    }
    assert len(center.roles) == 2
    assert all(entry.studyId in evidence_brief.evidence for entry in center.roles)


@pytest.mark.parametrize(
    ("times_out", "pipeline_status", "organizations_status"),
    [pytest.param(False, "no_matches", "no_matches", id="empty"),
     pytest.param(True, "outage", "unavailable", id="outage")],
)
def test_e07_distinguishes_empty_search_from_failure(
    index, monkeypatch, times_out, pipeline_status, organizations_status
):
    def search(_arguments, _profile):
        if times_out:
            raise httpx.ReadTimeout("Synthetic registry timeout")
        return RegistryResult(trials=[], retrievedAt=AS_OF, mode="live")

    monkeypatch.setattr(workflow, "search_clinical_trials", search)
    brief = workflow.build_workflow(index, lambda: None, lambda _: True).invoke({})["brief"]
    assert brief.sections.emergingTreatments.status == pipeline_status
    assert brief.sections.emergingTreatments.studies == []
    assert brief.sections.organizationsInvolved.status == organizations_status
    assert brief.sections.organizationsInvolved.organizations == []
